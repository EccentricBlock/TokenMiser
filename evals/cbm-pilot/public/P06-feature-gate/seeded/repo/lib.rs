#[cfg(feature = "fast")]
fn route() {}
#[cfg(not(feature = "fast"))]
fn route() { verify(); }
fn verify() {}
