from unittest.mock import Mock
from src.signing import sign


def test_policy_called():
    policy, signer = Mock(), Mock()
    sign('example', policy, signer)
    policy.validate.assert_called_once_with('example')
