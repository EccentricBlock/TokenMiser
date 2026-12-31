"""Credential mapping and bounded capture helpers; not a process sandbox."""
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import quote, quote_plus, urlsplit

AUTH = {'oauth': 'CLAUDE_CODE_OAUTH_TOKEN', 'auth-token': 'ANTHROPIC_AUTH_TOKEN', 'api-key': 'ANTHROPIC_API_KEY'}
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z', re.ASCII)
OS_KEYS = ('PATH', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TZ', 'SYSTEMROOT')


def read_named(name, source):
    if not isinstance(name, str) or len(name) > 128 or not NAME.fullmatch(name) or name in (*OS_KEYS,'HOME','USER','LOGNAME','SHELL','TMPDIR','CLAUDE_CONFIG_DIR','XDG_CONFIG_HOME','XDG_STATE_HOME','XDG_CACHE_HOME','PYTHONPATH','PYTHONHOME','NODE_OPTIONS','BASH_ENV','ENV') or name.startswith(('LD_', 'DYLD_')):
        raise ValueError('invalid environment variable name')
    value = source.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > 16384 or any(ord(c) < 32 or ord(c) == 127 or 0xD800<=ord(c)<=0xDFFF for c in value):
        raise ValueError('missing or invalid named environment value')
    return value


def environment(options, source, home):
    """Return child env, redaction values and endpoint fingerprint, never persist secrets."""
    mode = options.auth_mode
    if mode == 'inherited':
        # Explicitly admit one already-configured environment mechanism. No
        # discovery/copying of login files, provider selection or alias mapping.
        target=getattr(options,'inherit_auth_env',None)
        if target not in AUTH.values() or options.auth_token_env or options.auth_target_env:
            raise ValueError('inherited environment mechanism must be explicitly selected')
        if any(source.get(k) for k in AUTH.values() if k!=target):
            raise ValueError('ambiguous inherited authentication mechanisms')
        source_name=target
    else:
        if getattr(options,'inherit_auth_env',None):raise ValueError('conflicting inherited authentication selection')
        if mode not in AUTH or not options.auth_token_env:raise ValueError('explicit authentication mode and source name required')
        target=options.auth_target_env or AUTH[mode]
        if target!=AUTH[mode]:raise ValueError('unsupported authentication destination')
        source_name=options.auth_token_env
    if options.base_url_env and options.use_default_endpoint:
        raise ValueError('conflicting endpoint choices')
    if source_name == options.base_url_env:
        raise ValueError('authentication and endpoint source names must differ')
    if source_name in set(AUTH.values())|{'ANTHROPIC_BASE_URL'} and source_name!=target: raise ValueError('conflicting credential source')
    if options.base_url_env in AUTH.values(): raise ValueError('credential used as endpoint source')
    token = read_named(source_name, source)
    env = {k: source[k] for k in OS_KEYS if k in source and k not in (source_name, options.base_url_env)}
    env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(home / '.claude'), TMPDIR=str(home / 'tmp'),
               DISABLE_TELEMETRY='1', CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1', PYTHONDONTWRITEBYTECODE='1')
    env[target] = token
    secrets = [token]
    endpoint = 'default'
    if options.base_url_env:
        url = read_named(options.base_url_env, source)
        try:
            parts = urlsplit(url)
            _ = parts.port  # raises ValueError for a malformed or out-of-range port
        except ValueError:
            raise ValueError('invalid endpoint') from None
        if (not parts.hostname or parts.username is not None or parts.password is not None or parts.query or parts.fragment
                or '?' in url or '#' in url or any(c.isspace() or c == '\\' for c in url) or parts.scheme not in ('http', 'https')
                or (parts.scheme == 'http' and not (options.allow_loopback_http and parts.hostname in ('127.0.0.1', '::1', 'localhost')))):
            raise ValueError('invalid or unadmitted endpoint')
        hostname=parts.hostname
        try: ipaddress.ip_address(hostname)
        except ValueError:
            try: ascii_host=hostname.encode('idna').decode('ascii')
            except UnicodeError: raise ValueError('invalid hostname') from None
            if len(ascii_host)>253 or any(not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',label) for label in ascii_host.rstrip('.').split('.')): raise ValueError('invalid hostname') from None
        if parts.netloc.endswith(':') or '%' in parts.netloc: raise ValueError('invalid endpoint authority')
        # Endpoint fingerprint is permitted only for a noncredential endpoint.
        if len(token)>=8 and any(form in url for form in secret_forms([token])):
            raise ValueError('credential embedded in endpoint')
        env['ANTHROPIC_BASE_URL'] = url
        secrets.append(url)
        endpoint = hashlib.sha256(url.encode()).hexdigest()
    elif not options.use_default_endpoint:
        raise ValueError('select named base URL or explicitly admit default endpoint')
    if options.tool_search != 'auto':
        env['ENABLE_TOOL_SEARCH'] = 'true' if options.tool_search == 'enabled' else 'false'
    return env, secrets, endpoint


def secret_forms(secrets):
    forms = set()
    for secret in secrets:
        data = secret.encode()
        for b64 in (base64.b64encode(data).decode(), base64.urlsafe_b64encode(data).decode()):
            forms.update((b64, b64.rstrip('=')))
        forms.update((secret, quote(secret, safe=''), quote_plus(secret),
                      json.dumps(secret, ensure_ascii=True)[1:-1], json.dumps(secret, ensure_ascii=False)[1:-1],
                      data.hex(), data.hex().upper()))
    return sorted((v for v in forms if v), key=len, reverse=True)


def sanitise(raw, secrets):
    """Sanitise bounded text before persistence; refuse ambiguous decoded fragments.

    This is not a general secret detector or process sandbox. The caller must
    quarantine the complete attempt if either stream cannot be scanned safely.
    """
    text = raw.decode('utf-8', errors='strict')
    forms = secret_forms(secrets)
    for value in forms:
        text = text.replace(value, '[REDACTED]')
    text = re.sub(r'(?i)(Bearer\s+)[^\s"\\,;]+', r'\1[REDACTED]', text)
    # Preserve field names and JSON shape; duplicate keys must not be introduced.
    text = re.sub(r'(?i)("(?:api[_-]?key|authorization|access[_-]?token|refresh[_-]?token|password|secret|token)"\s*:\s*)"(?:[^"\\]|\\.)*"', r'\1"[REDACTED]"', text)
    # Detect alternate JSON escaping and fragmented secrets in string values.
    # No unsafe fragments are persisted when a known form survives decoding.
    chunks = []
    for match in re.finditer(r'"(?:[^"\\]|\\.)*"', text):
        try:
            value = json.loads(match.group())
        except (ValueError, UnicodeError):
            continue
        if isinstance(value, str):
            chunks.append(value)
    joined = ''.join(chunks)
    if any(v in text or v in joined for v in forms):
        raise ValueError('unsafe or fragmented retained evidence')
    # The credential itself is first in the ordered list; quarantine surviving
    # meaningful fragments, including fragments separated by JSON metadata.
    if secrets:
        token=secrets[0]
        if len(token)>=12:
            width=8
            fragments={token[i:i+width] for i in range(len(token)-width+1)}
            if (any(fragment in text or fragment in joined for fragment in fragments) if len(fragments) <= 128 else any(value[i:i+width] in fragments for value in (text, joined) for i in range(len(value)-width+1))):
                raise ValueError('possible partial credential in retained evidence')
    return text.encode()


def sanitise_streams(stdout, stderr, secrets):
    # Check both streams before writing either. Cross-channel fragments in
    # plain text are also refused; arbitrary interleaving is not reconstructible.
    out, err = sanitise(stdout, secrets), sanitise(stderr, secrets)
    forms = secret_forms(secrets)
    joined = out.decode() + err.decode()
    reverse = err.decode() + out.decode()
    if any(v in joined or v in reverse for v in forms):
        raise ValueError('cross-stream credential fragment')
    return out, err


def private_directory(path, create=False):
    path = Path(path).absolute()
    # Reject aliases in the entire path, not just the output directory.
    if path.resolve() != path:
        raise ValueError('unsafe output directory path')
    for ancestor in reversed(path.parents):
        if not ancestor.exists(): continue
        st=ancestor.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid not in (0,os.geteuid()) or st.st_mode&0o022 and not (st.st_uid==0 and st.st_mode&stat.S_ISVTX):
            raise ValueError('unsafe output directory ancestor')
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise ValueError('output directory must be owned and private')
    return path
