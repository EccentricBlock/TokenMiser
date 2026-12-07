interface Guard { function check() external; }
contract Router {
    function route(address target) external { Guard(target).check(); }
}
