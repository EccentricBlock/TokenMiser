macro_rules! dispatch { () => { () }; }
fn first() { dispatch!(); }
fn second() { verify(); }
fn verify() {}
