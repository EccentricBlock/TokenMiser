macro_rules! dispatch { () => { verify() }; }
fn first() { dispatch!(); }
fn second() { verify(); }
fn verify() {}
