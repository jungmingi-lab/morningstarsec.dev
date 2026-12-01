---
title: "approve 없이 토큰을 맡길 수 있을까? — ERC-2612 Permit과 Permit2"
date: "2026-12-01"
category: "블로그/기술문서"
tags: [Ethereum, ERC-2612, ERC-20, Permit2, PhantomFunction]
difficulty: "Research"
readTime: "9 min read"
summary: "ERC-20 approve를 서명으로 대신하는 ERC-2612의 구조와 한계, 이를 모든 토큰으로 넓힌 Permit2를 정리하고, 메인넷에서 USDC·USDT·WETH의 permit 지원 여부와 WETH의 phantom function을 확인했다."
---

DeFi를 처음 쓸 때 가장 헷갈렸던 것은 스왑 한 번에 트랜잭션이 두 번 필요하다는 점이었다. 먼저 Approve를 누르고, 그다음 Swap을 누른다. 가스도 두 번 내고 기다리는 시간도 두 번이다. ERC-2612는 이 중 첫 번째 단계를 오프체인 서명으로 바꾼다. 이 글에서는 ERC-2612의 구조와 한계, 이를 모든 토큰으로 넓힌 Uniswap의 Permit2를 정리하고, 메인넷에서 몇 가지 토큰을 직접 조회해 봤다. 그 과정에서 WETH의 `permit` 호출이 이상하게 성공하는 것을 확인했고, 이것이 실제 사고와 어떻게 연결되는지도 살펴봤다.

## ERC-20의 approve는 왜 불편할까?

ERC-20 토큰을 컨트랙트가 가져가려면 두 단계가 필요하다.

```text
① 사용자 → token.approve(router, amount)    // 트랜잭션 1
② 사용자 → router.swap(...)                  // 트랜잭션 2
            └→ token.transferFrom(사용자, ...)
```

트랜잭션이 두 번이라 번거롭기도 하지만, 더 큰 문제는 approve도 트랜잭션이라 ETH가 반드시 있어야 한다는 점이다. USDC만 받은 사용자는 가스를 낼 ETH가 없으면 아무것도 할 수 없다. 또 매번 approve하기가 불편해서 dApp이 `type(uint256).max`만큼 무한 승인을 받는 것이 관행처럼 자리 잡았다. 이 관행은 뒤에서 볼 사고의 피해를 키운 원인이기도 하다.

ERC-2612는 approve를 [EIP-712](/writeups/eip-712-typed-data-signing/) 서명으로 대신할 수 있게 해 첫 두 문제를 줄인다. [ERC-2612](https://eips.ethereum.org/EIPS/eip-2612)

## permit은 어떻게 동작할까?

ERC-2612가 추가하는 함수는 세 개다.

```solidity
function permit(address owner, address spender, uint256 value,
                uint256 deadline, uint8 v, bytes32 r, bytes32 s) external;
function nonces(address owner) external view returns (uint256);
function DOMAIN_SEPARATOR() external view returns (bytes32);
```

사용자는 `Permit(address owner,address spender,uint256 value,uint256 nonce,uint256 deadline)` 구조체에 EIP-712로 서명한다. `permit()`은 `deadline`이 지나지 않았는지 확인하고, 서명을 복구해 `owner`와 같은지 검사한 뒤 `nonces[owner]`를 1 올리고 allowance를 설정한다. nonce 덕분에 같은 서명은 한 번만 쓸 수 있다.

흐름은 이렇게 바뀐다.

```text
① 사용자 → (오프체인) Permit 서명                // 가스 없음
② 사용자 → router.swapWithPermit(..., v, r, s)  // 트랜잭션 1
            ├→ token.permit(...)
            └→ token.transferFrom(...)
```

②를 다른 사람이 대신 제출하면 사용자는 ETH 없이도 토큰을 쓸 수 있다.

## 메인넷에서 직접 확인한 것

ERC-2612는 토큰 컨트랙트가 직접 구현해야 한다. 이미 배포된 토큰은 코드를 바꿀 수 없으니 모든 토큰이 지원하지는 않을 것이라고 예상했다. 공개 RPC로 세 토큰의 `DOMAIN_SEPARATOR()`(선택자 `0x3644e515`)를 호출해 봤다.

| 토큰 | 호출 결과 | 해석 |
| --- | --- | --- |
| USDC | `0x06c37168…cae335` | permit 지원. 프록시 구조라 이후 버전에서 추가할 수 있었다. |
| USDT | `execution reverted` | 함수가 없어 호출이 실패한다. |
| WETH9 | `0x` (성공, 빈 반환값) | permit을 지원하지 않는데 호출이 실패하지 않는다. |

USDT의 결과는 예상대로였다. 그런데 WETH는 함수가 없는데도 호출이 되돌려지지 않았다. 확인을 위해 WETH에 `permit(...)`(선택자 `0xd505accf`)을 아무 값이나 넣은 서명으로 호출해 봤고, 이번에도 오류 없이 끝났다.

참고로 DAI는 ERC-2612보다 먼저 만들어져 `permit(holder, spender, nonce, expiry, allowed, v, r, s)`라는 다른 형식의 함수를 쓴다. 이름이 같아도 인자가 달라 표준 permit 코드로는 호출할 수 없다.

## WETH의 permit은 왜 성공할까?

원인은 WETH9의 fallback 함수다.

```solidity
function() public payable { deposit(); }
```

호출한 함수가 컨트랙트에 없으면 fallback이 실행되고, WETH9의 fallback은 `deposit()`을 호출한다. 보낸 ETH가 0이면 아무 일도 일어나지 않고 그대로 성공한다. 존재하지 않는 함수가 조용히 성공하는 이런 경우를 phantom function이라고 부른다. [Dedaub — Phantom Functions](https://dedaub.com/blog/phantom-functions-and-the-billion-dollar-no-op/)

이 동작은 2022년 1월 Multichain(구 AnySwap) 라우터 사고와 연결된다. 공개된 사후 분석을 바탕으로 흐름을 단순화하면 다음과 같다.

```solidity
function anySwapOutUnderlyingWithPermit(address from, address token, ..., v, r, s) {
    address underlying = AnyswapV1ERC20(token).underlying(); // 공격자가 만든 토큰이면 WETH를 반환
    IERC20(underlying).permit(from, address(this), amount, deadline, v, r, s); // fallback으로 성공
    IERC20(underlying).safeTransferFrom(from, address(this), amount);         // 기존 무한 승인으로 성공
}
```

공격자는 `underlying()`이 WETH를 반환하는 가짜 토큰 주소를 넘겼다. WETH의 `permit`은 어떤 서명을 넣어도 성공하고, 피해자가 예전에 라우터에 해 둔 무한 승인 때문에 `transferFrom`도 통과한다. 그 결과 라우터에 WETH를 승인해 둔 사용자들의 자산이 빠져나갔다. 이번 글에서는 사고를 재현하지 않았고, WETH의 phantom function 동작만 직접 확인했다.

이 사례에서 얻은 교훈은 세 가지였다. 첫째, permit 호출이 되돌려지지 않았다고 permit이 성공한 것은 아니다. permit 뒤에 allowance를 직접 확인하거나, 지원이 확인된 토큰만 받아야 한다. 둘째, 사용자가 넘긴 주소에서 꺼낸 다른 주소를 그대로 믿으면 안 된다. 셋째, 무한 승인은 컨트랙트의 버그를 과거 모든 사용자에게 퍼뜨린다.

## permit 서명을 먼저 써 버리면?

permit 서명은 멤풀에서 누구나 볼 수 있다. 그래서 다른 사람이 같은 `(v, r, s)`로 `token.permit()`을 먼저 호출할 수 있다. 그러면 nonce가 이미 소모돼, 원래 트랜잭션 안의 permit 호출이 실패하고 전체 트랜잭션이 되돌려진다. 자산을 빼앗기지는 않지만 서비스 이용을 방해할 수 있다. OpenZeppelin은 permit 실패를 무시하고 allowance를 따로 확인하는 패턴을 안내한다. [OpenZeppelin IERC20Permit](https://docs.openzeppelin.com/contracts/5.x/api/token/erc20#IERC20Permit)

```solidity
try IERC20Permit(token).permit(owner, address(this), value, deadline, v, r, s) {} catch {}
require(IERC20(token).allowance(owner, address(this)) >= value);
```

## Permit2는 무엇을 바꿨나?

ERC-2612는 토큰이 지원해야만 쓸 수 있다는 한계가 있다. Uniswap이 2022년 공개한 Permit2는 사용자와 토큰 사이에 permit을 지원하는 컨트랙트를 하나 두는 방식으로 이 문제를 풀었다. 별도의 ERC 표준은 아니지만 여러 체인에 같은 주소(`0x000000000022D473030F116dDEE9F6B43aC78BA3`)로 배포돼 있다. [Uniswap Permit2](https://github.com/Uniswap/permit2)

```text
① 사용자 → token.approve(Permit2, max)    // 토큰마다 한 번만. USDT, WETH도 가능
② 사용자 → (오프체인) Permit2 서명
③ 사용자 → router.swap(..., signature)
            └→ Permit2가 서명을 검증하고 token.transferFrom 실행
```

Permit2는 순서대로 증가하는 nonce 대신 비트맵 nonce를 써서 여러 서명을 순서와 상관없이 쓸 수 있게 했다. allowance 자체에도 만료 시간을 둘 수 있고, 여러 토큰을 한 번에 승인하는 `PermitBatch`, 주문 정보를 같은 서명에 묶는 witness도 지원한다. 메인넷에서 Permit2의 코드가 배포돼 있고, `DOMAIN_SEPARATOR()`가 `version` 없는 도메인으로 직접 계산한 값과 같다는 것도 확인했다. 계산 과정은 [EIP-712 글](/writeups/eip-712-typed-data-signing/)에 적었다.

다만 Permit2를 쓰면 사용자는 Permit2에 무한 승인을 해 두게 된다. 그 결과 Permit2 서명 하나가 여러 토큰 전체에 대한 권한이 될 수 있다. 서명 피싱에서 `PermitBatch` 서명을 노리는 경우가 늘어난 이유이고, 지갑들이 Permit2 서명을 따로 해석해 경고를 보여주게 된 배경이기도 하다.

## 어디에서 쓰이고 있을까?

OpenZeppelin의 `ERC20Permit`을 상속하면 ERC-2612를 바로 지원할 수 있어서, 최근 배포되는 토큰은 대부분 permit을 갖고 있다. Aave V3는 `supplyWithPermit`, `repayWithPermit`처럼 permit을 받는 함수를 제공하고, Uniswap의 Universal Router와 UniswapX는 Permit2를 기반으로 동작한다. USDC의 permit과 릴레이어를 조합하면 ETH가 없는 사용자도 결제를 할 수 있다.

## 정리와 다음에 확인할 것

ERC-2612는 함수 세 개짜리 작은 표준이지만, approve 없이 토큰을 쓰고 가스 없이 결제하는 흐름을 가능하게 했다. 동시에 서명 한 번이 얼마나 큰 권한이 될 수 있는지도 보여줬다. 가장 기억에 남은 것은 WETH의 permit이 성공하는 것을 직접 확인한 장면이었다. "호출이 실패하지 않았다"와 "의도한 동작을 했다"는 다른 이야기라는 것을 다시 생각하게 됐다.

다음에는 메인넷 포크 환경에서 Multichain 라우터와 비슷한 구조의 작은 컨트랙트를 만들어, phantom function이 어떻게 검증을 통과하는지와 allowance 확인을 추가하면 어떻게 막히는지 직접 비교해 보려 한다.

## 참고 자료

- [ERC-2612: Permit Extension for EIP-20 Signed Approvals](https://eips.ethereum.org/EIPS/eip-2612)
- [EIP-712: Typed structured data hashing and signing](https://eips.ethereum.org/EIPS/eip-712)
- [Uniswap Permit2 저장소](https://github.com/Uniswap/permit2)
- [OpenZeppelin Contracts — ERC20 (ERC20Permit, IERC20Permit)](https://docs.openzeppelin.com/contracts/5.x/api/token/erc20)
- [Dedaub — Phantom Functions and the Billion-Dollar No-op](https://dedaub.com/blog/phantom-functions-and-the-billion-dollar-no-op/)
