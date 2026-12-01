---
title: "서명 요청 창은 어떻게 읽을 수 있게 됐을까? — EIP-712 구조화 데이터 서명"
date: "2026-12-01"
category: "블로그/기술문서"
tags: [Ethereum, EIP-712, Signature, 서명피싱, 블록체인]
difficulty: "Research"
readTime: "8 min read"
summary: "EIP-712가 등장한 배경과 typeHash·domain separator 인코딩 규칙을 정리하고, USDC와 Permit2의 DOMAIN_SEPARATOR를 직접 계산해 메인넷 값과 비교했다."
---

Uniswap에서 토큰을 스왑하거나 Safe 멀티시그에서 트랜잭션을 승인하면, 지갑에 필드별로 정리된 서명 요청 창이 뜬다. 예전에는 이 창에 의미를 알 수 없는 16진수 해시만 보였다고 한다. 이 차이를 만든 것이 EIP-712다. 오프체인 서명은 가스가 들지 않아 DeFi 곳곳에서 쓰이지만, 동시에 서명 피싱이 가장 많이 일어나는 지점이기도 하다. 이 글에서는 EIP-712의 인코딩 규칙을 정리하고, 실제 컨트랙트의 값을 직접 계산해 맞는지 확인했다.

## EIP-712 이전에는 무엇에 서명했나?

EIP-712 이전에는 오프체인 메시지에 서명하는 방법이 크게 두 가지였다.

`eth_sign`은 임의의 32바이트 해시에 서명한다. 사용자는 해시값만 보게 되는데, 그 해시가 사실 트랜잭션 해시일 수도 있었다. "로그인 서명"이라고 속여 송금 트랜잭션에 서명하게 만드는 공격이 가능했던 이유다.

`personal_sign`은 EIP-191 형식에 따라 `"\x19Ethereum Signed Message:\n"`과 길이를 앞에 붙여 트랜잭션과 구분한다. 이 방식은 안전하지만 사람이 읽는 문자열용이라, 컨트랙트가 주문 금액이나 만료 시간 같은 값을 꺼내 검증하기는 어렵다. [EIP-191](https://eips.ethereum.org/EIPS/eip-191)

탈중앙화 거래소의 주문처럼 여러 필드로 이루어진 데이터에 서명하고, 그 서명을 온체인에서 효율적으로 검증하려는 요구가 커지면서 EIP-712가 나왔다. 내가 이해한 목표는 세 가지다. 지갑이 필드명과 값을 보여줄 수 있어야 하고, 컨트랙트가 같은 해시를 쉽게 다시 계산할 수 있어야 하며, 다른 앱이나 체인에서 같은 서명을 재사용할 수 없어야 한다. [EIP-712](https://eips.ethereum.org/EIPS/eip-712)

## 최종적으로 서명하는 값

EIP-712에서 서명하는 값은 다음 다이제스트 하나다.

```text
digest = keccak256("\x19\x01" ‖ domainSeparator ‖ hashStruct(message))
```

`\x19`는 EIP-191 접두어로 RLP로 인코딩된 트랜잭션과 겹치지 않게 하고, `\x01`은 EIP-191의 버전 중 "EIP-712 구조화 데이터"를 뜻한다.

`hashStruct`는 구조체의 타입 정보와 값을 함께 해시한다.

```text
hashStruct(s) = keccak256(typeHash ‖ encodeData(s))
typeHash      = keccak256(encodeType(typeOf(s)))
```

예를 들어 `Mail(address from,address to,string contents)`라는 구조체라면 이 문자열의 keccak256이 `typeHash`가 된다. `encodeData`는 각 필드를 32바이트로 이어 붙인 것인데, 타입에 따라 규칙이 다르다. `address`나 `uint256` 같은 고정 크기 값은 32바이트로 채우고, `string`과 `bytes`는 내용의 keccak256을 넣는다. 배열은 원소들의 인코딩을 이어 붙여 해시하고, 중첩 구조체는 다시 `hashStruct`를 적용한다. 중첩 구조체가 있으면 참조하는 타입 정의를 알파벳 순서로 `encodeType` 뒤에 붙인다.

## domain separator가 재사용을 막는다

`domainSeparator`는 `EIP712Domain` 구조체의 `hashStruct`다. 이 구조체에는 `name`, `version`, `chainId`, `verifyingContract`, `salt`가 들어갈 수 있고, 모든 필드는 선택이다. 쓰는 필드만 타입 문자열에 넣는다.

도메인이 다이제스트에 섞이기 때문에 같은 메시지라도 체인이 다르면(`chainId`), 검증하는 컨트랙트가 다르면(`verifyingContract`) 서명이 무효가 된다. 서명 방식을 바꿀 때 `version`을 올리면 이전 서명을 쓸 수 없게 할 수도 있다.

Solidity에서 검증하는 코드는 대략 다음과 같다.

```solidity
bytes32 structHash = keccak256(abi.encode(
    MAIL_TYPEHASH, m.from, m.to, keccak256(bytes(m.contents))
));
bytes32 digest = keccak256(abi.encodePacked("\x19\x01", DOMAIN_SEPARATOR, structHash));
address signer = ECDSA.recover(digest, v, r, s);
require(signer == m.from);
```

실무에서는 OpenZeppelin의 `EIP712` 컨트랙트를 상속하고 `_hashTypedDataV4`를 쓰는 경우가 많다. 이 구현은 체인 ID가 배포 당시와 달라지면 domain separator를 다시 계산한다. `ECDSA.recover`는 서명의 `s` 값 범위를 검사하고 복구 결과가 `address(0)`이면 되돌린다. [OpenZeppelin EIP712](https://docs.openzeppelin.com/contracts/5.x/api/utils/cryptography#EIP712)

## 메인넷에서 직접 확인한 것

계산 규칙을 정말 이해했는지 확인하려고, 두 컨트랙트의 `DOMAIN_SEPARATOR()`를 공개 RPC로 조회하고 같은 값을 직접 계산해 비교했다. 함수 선택자는 `0x3644e515`이고, keccak256은 외부 라이브러리 없이 Python으로 직접 구현해 썼다.

먼저 USDC(`0xA0b86991…eB48`)다. `name`, `version`, `chainId`, `verifyingContract` 네 필드를 쓴다고 가정하고 계산했다.

```python
TD = keccak("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)")
ds = keccak(TD + keccak("USD Coin") + keccak("2") + uint256(1) + pad32(USDC))
```

계산 결과와 온체인 값이 모두 `0x06c37168…cae335`로 같았다. USDC의 서명 도메인은 이름 `"USD Coin"`, 버전 `"2"`라는 것을 알 수 있다.

다음은 Uniswap의 Permit2(`0x00000000…78BA3`)다. Permit2의 소스를 보면 도메인에 `version` 필드가 없다. 그래서 타입 문자열에서 `version`을 뺀 형태로 계산했고, 결과가 온체인 값 `0x866a5aba…903e3f28`과 일치했다. [Uniswap Permit2](https://github.com/Uniswap/permit2)

```python
TD = keccak("EIP712Domain(string name,uint256 chainId,address verifyingContract)")
ds = keccak(TD + keccak("Permit2") + uint256(1) + pad32(PERMIT2))
```

이 과정에서 도메인에 어떤 필드를 넣는지가 프로토콜마다 다르다는 것을 체감했다. 프론트엔드가 `version: "1"`을 임의로 넣으면 완전히 다른 다이제스트가 나와 서명 검증이 실패한다. ERC-5267은 이 문제 때문에 컨트랙트가 `eip712Domain()` 함수로 자신의 도메인 구성을 알려주도록 표준화했다. [ERC-5267](https://eips.ethereum.org/EIPS/eip-5267)

## 어디에서 쓰이고 있을까?

가장 대표적인 예는 토큰 승인을 서명으로 대신하는 ERC-2612 permit이다. USDC처럼 permit을 지원하는 토큰은 `Permit(owner, spender, value, nonce, deadline)` 구조체에 서명을 받는다. 이 내용은 [ERC-2612 글](/writeups/erc-2612-permit-and-permit2/)에서 따로 정리했다.

이 밖에도 Permit2와 UniswapX의 주문, OpenSea Seaport의 NFT 리스팅, Safe의 `SafeTx` 승인, 거버넌스 컨트랙트의 `castVoteBySig`가 EIP-712 서명을 쓴다. 공통점은 사용자는 서명만 하고 가스는 릴레이어나 매칭 엔진, 실행자가 낸다는 구조다.

## 보안에서 주의할 점

EIP-712는 서명 내용을 사람이 읽을 수 있게 만들었지만, 사람이 실제로 읽는다는 보장은 없다. 가짜 에어드랍 사이트가 "지갑 인증"이라며 permit이나 Seaport 주문 서명을 요청하고, 그 서명으로 토큰이나 NFT를 가져가는 피싱이 반복돼 왔다. 트랜잭션이 아니므로 가스도 들지 않고, 지갑에 따라 경고가 약하게 뜨는 경우도 있다.

컨트랙트를 구현하거나 검토할 때는 다음을 확인한다.

- 메시지에 `nonce`가 있는가? 없으면 같은 서명을 여러 번 제출할 수 있다.
- `deadline`을 검사하는가? 없으면 오래된 서명이 계속 유효하다.
- 도메인에 `chainId`와 `verifyingContract`가 들어가는가? 빠지면 다른 체인이나 컨트랙트에서 서명을 재사용할 수 있다.
- `ecrecover` 결과가 `address(0)`인 경우를 거부하는가?
- `typeHash` 문자열에 오타나 공백이 없는가? 지갑이 계산한 값과 달라 검증이 항상 실패한다.

정리하면 "이 서명은 어느 체인의 어느 컨트랙트에서, 몇 번째로, 언제까지 유효한가"에 모두 답할 수 있어야 한다.

## 정리와 다음에 확인할 것

EIP-712를 공부하며 서명 요청 창의 필드 하나하나가 결국 typeHash와 domain separator 계산으로 이어진다는 것을 이해했다. USDC와 Permit2의 값을 직접 계산해 맞춰 보는 과정에서, 도메인 필드 하나의 차이로 다이제스트가 완전히 달라지는 것도 확인했다.

이번에는 domain separator까지만 계산했다. 다음에는 테스트넷에서 직접 `Mail` 같은 구조체에 서명을 만들고, 지갑이 보여주는 내용과 컨트랙트가 복구한 서명자가 같은지 확인해 보려 한다. 중첩 구조체와 배열이 들어간 타입에서 `encodeType` 순서를 틀리면 어떤 결과가 나오는지도 실험해 보고 싶다.

## 참고 자료

- [EIP-712: Typed structured data hashing and signing](https://eips.ethereum.org/EIPS/eip-712)
- [EIP-191: Signed Data Standard](https://eips.ethereum.org/EIPS/eip-191)
- [ERC-5267: Retrieval of EIP-712 domain](https://eips.ethereum.org/EIPS/eip-5267)
- [OpenZeppelin Contracts — Cryptography (EIP712, ECDSA)](https://docs.openzeppelin.com/contracts/5.x/api/utils/cryptography)
- [Uniswap Permit2 저장소](https://github.com/Uniswap/permit2)
