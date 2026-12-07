interface Guard { function check() external; }
contract Router {
    function route(address target) external { target.delegatecall(abi.encodeWithSignature("check()")); }
}
