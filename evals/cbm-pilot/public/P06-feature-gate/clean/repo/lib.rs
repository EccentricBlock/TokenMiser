#[cfg(feature = "fast")]
fn route() { verify(); }
#[cfg(not(feature = "fast"))]
fn route() { verify(); }
fn verify() {}
