---
title: "업그레이드되는 컨트랙트는 로직 주소를 어디에 둘까? — ERC-1967 프록시 저장 슬롯"
date: "2026-12-01"
category: "블로그/기술문서"
tags: [Ethereum, ERC-1967, Proxy, Upgradeable, SmartContract]
difficulty: "Research"
readTime: "8 min read"
summary: "프록시 패턴의 storage collision 문제와 ERC-1967 표준 슬롯을 정리하고, eth_getStorageAt으로 Aave V3 Pool과 USDC의 슬롯을 직접 읽어 표준 이전과 이후의 차이를 확인했다."
---

스마트 컨트랙트는 한 번 배포하면 코드를 고칠 수 없다고 배웠다. 그런데 USDC나 Aave 같은 큰 프로토콜은 버그를 고치고 기능을 추가한다. 비결은 프록시 패턴이고, 그 프록시가 로직 컨트랙트 주소를 어디에 저장할지 정한 표준이 ERC-1967이다. 스펙은 짧지만, 블록 익스플로러의 "Read as Proxy" 버튼부터 업그레이드 관련 사고까지 많은 것이 이 위에 있다. 이 글에서는 ERC-1967이 왜 필요했는지 정리하고, 메인넷 컨트랙트의 저장 슬롯을 직접 읽어 봤다.

## 프록시는 어떻게 코드를 바꿀까?

프록시 패턴의 구조는 다음과 같다.

```text
사용자 ─call→ Proxy (상태 저장) ─delegatecall→ Implementation (로직)
```

`delegatecall`은 호출받은 컨트랙트의 코드를 호출한 컨트랙트의 storage에서 실행한다. 그래서 잔고 같은 상태는 Proxy에 남고, Proxy가 가리키는 Implementation 주소만 바꾸면 로직이 바뀐다.

문제는 Proxy도 Implementation 주소를 자기 storage 어딘가에 저장해야 한다는 점이다. 가장 단순하게 첫 번째 변수로 두면 다음과 같은 일이 생긴다.

```solidity
contract NaiveProxy { address implementation; } // slot 0
contract TokenV1    { address owner; }          // slot 0 → 충돌
```

Implementation이 `owner`를 쓰는 순간 Proxy의 `implementation` 값이 덮어씌워진다. 이것을 storage collision이라고 한다.

## 표준이 없을 때는 프로젝트마다 달랐다

초기 프로젝트들은 충돌을 피하려고 각자 해시로 만든 슬롯을 썼다. 예를 들어 OpenZeppelin의 전신인 ZeppelinOS는 `keccak256("org.zeppelinos.proxy.implementation")`을 썼다. 충돌은 피할 수 있었지만, 블록 익스플로러나 보안 도구가 어떤 컨트랙트가 프록시인지, 로직이 어디 있는지를 공통된 방법으로 알 수 없었다. 감사하는 사람도 프로젝트마다 슬롯을 따로 찾아야 했다.

ERC-1967은 이 슬롯을 세 개로 표준화했다. [ERC-1967](https://eips.ethereum.org/EIPS/eip-1967)

| 용도 | 정의 | 슬롯 |
| --- | --- | --- |
| Implementation | `keccak256('eip1967.proxy.implementation') - 1` | `0x360894a1…382bbc` |
| Admin | `keccak256('eip1967.proxy.admin') - 1` | `0xb5312768…5d6103` |
| Beacon | `keccak256('eip1967.proxy.beacon') - 1` | `0xa3f0ad74…133d50` |

세 값은 직접 keccak256을 계산해 스펙의 값과 같은지 확인했다.

## 왜 해시에서 1을 뺄까?

처음에는 `- 1`이 왜 필요한지 이해가 안 됐다. Solidity의 mapping과 동적 배열은 `keccak256(키 ‖ 슬롯)` 같은 해시 결과를 저장 위치로 쓴다. 슬롯이 어떤 문자열의 keccak256 그대로라면, 원리상 해시 입력을 아는 저장 위치와 겹칠 여지가 남는다. 1을 빼면 "해시 결과가 이 값이 되는 입력"을 아무도 모르는 슬롯이 된다. 그래서 컴파일러가 계산하는 어떤 저장 위치와도 겹치지 않는다는 보장이 더 강해진다.

ERC-1967은 슬롯과 함께 `Upgraded(address indexed implementation)`, `AdminChanged`, `BeaconUpgraded` 이벤트도 정의한다. 슬롯은 현재 상태를, 이벤트는 바뀐 기록을 보여준다. 모니터링 도구는 `Upgraded` 이벤트를 구독해 업그레이드를 감지할 수 있다.

## 같은 슬롯 위에 여러 패턴이 있다

ERC-1967은 주소를 어디에 저장할지만 정하고, 누가 어떻게 업그레이드할지는 정하지 않는다. 그래서 같은 슬롯을 쓰는 여러 패턴이 있다.

Transparent Proxy는 업그레이드 함수를 프록시에 두고, admin이 호출하면 관리 함수만, 다른 사람이 호출하면 로직만 실행한다. 함수 선택자가 겹치는 문제를 막는 대신 호출할 때마다 admin 확인 비용이 든다. UUPS(EIP-1822)는 업그레이드 함수를 Implementation에 둬서 프록시가 가볍다. 대신 업그레이드 함수를 빠뜨린 Implementation으로 바꾸면 더 이상 업그레이드할 수 없다. Beacon Proxy는 여러 프록시가 하나의 beacon을 바라보게 해서, beacon만 바꾸면 모든 프록시가 함께 업그레이드된다. [EIP-1822](https://eips.ethereum.org/EIPS/eip-1822)

## 메인넷에서 직접 확인한 것

공개 RPC의 `eth_getStorageAt`으로 실제 프록시의 슬롯을 읽어 봤다.

먼저 Aave V3 Pool(`0x87870Bca…A4E2`)의 implementation 슬롯을 조회했다.

```text
eth_getStorageAt(AaveV3Pool, 0x360894a1…382bbc)
→ 0x000…004295fe69b3e978eb511e4558b4407ad871612fcb
```

ERC-1967 슬롯에 로직 컨트랙트 주소가 들어 있었다. Aave V3 Pool이 ERC-1967 슬롯을 쓰는 프록시라는 것을 저장 값으로 확인했다.

다음으로 USDC(`0xA0b86991…eB48`)의 같은 슬롯을 조회했더니 0이었다. USDC가 프록시라는 것은 알고 있었기 때문에, ZeppelinOS가 쓰던 슬롯을 다시 조회해 봤다.

```text
eth_getStorageAt(USDC, 0x360894a1…382bbc)  → 0x000…000
eth_getStorageAt(USDC, keccak256("org.zeppelinos.proxy.implementation"))
                                           → 0x000…0043506849d7c04f9138d1a2050bbf3a0c054402dd
```

USDC는 2018년, ERC-1967이 확정되기 전에 ZeppelinOS의 프록시로 배포됐다. 그래서 표준 슬롯은 비어 있고 ZeppelinOS 슬롯에 로직 주소가 있다. 이 주소에 실제로 약 23KB의 코드가 배포돼 있는 것도 확인했다. 표준 이전에는 프록시마다 슬롯이 달랐다는 설명을 메인넷 값으로 직접 본 셈이다.

Foundry를 쓴다면 같은 조회를 다음처럼 할 수 있다.

```bash
cast storage <proxy> 0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc --rpc-url $RPC
cast implementation <proxy> --rpc-url $RPC
```

모든 프록시가 ERC-1967을 쓰는 것은 아니라는 점도 기억해 둘 만하다. 예를 들어 Safe 프록시는 singleton 주소를 slot 0에 저장하는 자체 방식을 쓴다.

## 보안에서 주의할 점

ERC-1967은 프록시 자체의 슬롯 충돌을 막아 줄 뿐이다. 업그레이드 가능한 컨트랙트의 사고는 주로 그 주변에서 일어났다.

가장 대표적인 것은 초기화되지 않은 Implementation이다. 프록시 패턴에서는 생성자 대신 `initialize()`를 쓰는데, Implementation 컨트랙트 자체를 초기화하지 않으면 누구나 Implementation에 `initialize()`를 호출해 owner가 될 수 있다. 2021년 9월 공개된 OpenZeppelin UUPS 취약점(4.1.0~4.3.1)은 이 상태에서 `upgradeToAndCall`로 `selfdestruct`를 실행해 Implementation을 없애면, 그것을 가리키는 프록시가 모두 동작하지 않게 될 수 있다는 문제였다. 2022년에는 Wormhole 이더리움 브릿지의 Implementation이 초기화되지 않은 상태로 발견돼 버그 바운티가 지급되기도 했다. 지금은 Implementation 생성자에서 `_disableInitializers()`를 호출하는 것이 기본 대응이다. [OpenZeppelin Initializable](https://docs.openzeppelin.com/contracts/5.x/api/proxy#Initializable)

업그레이드할 때 변수 순서가 바뀌는 것도 문제다. V2에서 변수 사이에 새 변수를 끼워 넣으면 기존 데이터가 다른 변수로 읽힌다. ERC-1967은 이것까지 막지 않는다. 변수를 끝에만 추가하거나, 저장 위치를 이름공간으로 나누는 ERC-7201을 쓰는 방법이 있다. OpenZeppelin v5는 ERC-7201 방식으로 바뀌었다. [ERC-7201](https://eips.ethereum.org/EIPS/eip-7201)

결국 admin 권한을 가진 쪽이 로직 전체를 바꿀 수 있다. 업그레이드 가능한 컨트랙트를 볼 때는 admin 슬롯의 주소가 개인 지갑인지, 멀티시그나 타임락인지, `Upgraded` 이벤트를 감시하고 있는지를 함께 확인해야 한다.

## 정리와 다음에 확인할 것

ERC-1967은 새 기능을 더하는 표준이 아니라 "모두 같은 곳을 보자"는 약속이라고 이해했다. Aave V3와 USDC의 슬롯을 직접 읽어 보니, 이 약속이 없던 시절과 있는 지금의 차이가 저장 값 하나로 드러났다.

이번에는 슬롯 값만 읽었다. 다음에는 로컬 환경에서 UUPS 프록시를 배포하고, Implementation을 초기화하지 않았을 때 어떤 함수가 누구에게 열려 있는지와 `_disableInitializers()`를 넣으면 어떻게 막히는지 직접 비교해 보려 한다.

## 참고 자료

- [ERC-1967: Proxy Storage Slots](https://eips.ethereum.org/EIPS/eip-1967)
- [EIP-1822: Universal Upgradeable Proxy Standard (UUPS)](https://eips.ethereum.org/EIPS/eip-1822)
- [ERC-7201: Namespaced Storage Layout](https://eips.ethereum.org/EIPS/eip-7201)
- [OpenZeppelin Contracts — Proxies](https://docs.openzeppelin.com/contracts/5.x/api/proxy)
- [Foundry Book — cast storage](https://getfoundry.sh/cast/reference/storage)
