---
title: "가스비는 누가 정할까? — EIP-1559 수수료 시장을 메인넷에서 확인하기"
date: "2026-12-01"
category: "블로그/기술문서"
tags: [Ethereum, EIP-1559, Gas, London, 블록체인]
difficulty: "Research"
readTime: "8 min read"
summary: "EIP-1559가 가스비 경매를 base fee와 tip 구조로 바꾼 이유를 정리하고, 공개 RPC로 메인넷 블록을 조회해 base fee 공식과 트랜잭션 타입 분포를 직접 확인했다."
---

지갑에서 이더리움 트랜잭션을 보내면 `Max fee`와 `Max priority fee`라는 두 칸이 보인다. 처음에는 둘 다 "내가 낼 돈" 정도로만 이해했다. EIP-1559를 읽고 나니 두 값은 역할이 전혀 다르고, 그중 하나는 아무도 받지 않고 사라진다는 것을 알게 됐다. 이 글에서는 EIP-1559가 왜 나왔는지, 어떻게 동작하는지 정리하고, 공개 RPC로 메인넷 블록을 조회해 스펙의 공식이 실제 값과 맞는지 확인했다.

## London 이전의 가스비는 경매였다

EIP-1559 이전에는 사용자가 `gasPrice`를 적어 내면 채굴자가 비싼 트랜잭션부터 블록에 담았다. 가장 높게 부른 사람이 자기가 부른 가격을 그대로 내는 1등 가격 경매(first-price auction) 구조다. [EIP-1559](https://eips.ethereum.org/EIPS/eip-1559)

이 방식에는 세 가지 문제가 있었다. 첫째, 다음 블록에 들어가려면 얼마를 내야 하는지 아무도 정확히 알 수 없었다. 지갑은 과거 블록을 보고 추측했고, 혼잡할 때는 과다 지불이 흔했다. 둘째, 블록 크기가 고정돼 있어 수요가 몰리면 처리량은 그대로인 채 가격만 올랐다. 셋째, 수수료가 전부 채굴자에게 가기 때문에 채굴자가 자기 트랜잭션으로 블록을 채워 가격을 끌어올릴 유인이 있었다.

EIP-1559는 이 문제를 프로토콜이 정하는 기준 가격, 즉 base fee로 풀려고 했다. 2021년 8월 London 하드포크(블록 12,965,000)에서 적용됐다.

## 수수료를 두 부분으로 나눈다

EIP-1559에서 가스당 실제 지불 가격은 다음과 같이 나뉜다.

```text
실제 가스 가격 = baseFee + priorityFee
                (소각)    (블록 제안자 몫)
```

base fee는 블록마다 하나로 정해지고, 그 블록에 들어간 모든 트랜잭션이 같은 값을 낸다. 이 값은 이전 블록이 얼마나 찼는지로 결정되며, 지불된 base fee는 누구에게도 가지 않고 소각된다. priority fee는 블록 제안자에게 주는 팁이다.

블록에는 gas target과 gas limit이 있고, limit은 target의 2배다. 블록은 순간적으로 target의 2배까지 커질 수 있지만, 그러면 다음 블록의 base fee가 오른다. 갱신 공식은 다음과 같다.

```python
# BASE_FEE_MAX_CHANGE_DENOMINATOR = 8 → 블록당 최대 ±12.5%
if parent_gas_used > parent_gas_target:
    delta = parent_base_fee * (parent_gas_used - parent_gas_target) // parent_gas_target // 8
    base_fee = parent_base_fee + max(delta, 1)
else:
    delta = parent_base_fee * (parent_gas_target - parent_gas_used) // parent_gas_target // 8
    base_fee = parent_base_fee - delta
```

블록이 꽉 차면(target의 200%) 다음 base fee는 12.5% 오르고, 비어 있으면 12.5% 내려간다. 수요가 계속 높으면 가격이 지수적으로 올라 결국 수요가 줄고, 블록 사용률은 target 근처로 돌아온다. 가격보다 블록 크기가 먼저 흔들리고 가격은 천천히 따라오는 구조라고 이해했다.

## base fee를 왜 소각할까?

처음에는 소각이 ETH 공급을 줄이기 위한 장치라고 생각했다. 그런데 스펙의 설명을 읽어 보면 목적은 인센티브 쪽에 가깝다. base fee를 블록 제안자에게 준다면, 제안자가 자기 트랜잭션으로 블록을 채워 base fee를 올리고 그 돈을 다시 자기가 받을 수 있다. 소각은 이 순환을 끊는다. 공급 감소는 그 결과로 따라오는 효과다. [EIP-1559 Rationale](https://eips.ethereum.org/EIPS/eip-1559)

## 사용자는 가격 대신 상한선을 정한다

EIP-1559는 EIP-2718의 타입 트랜잭션 구조 위에 `0x02` 타입을 추가했다. 사용자는 가격을 맞히는 대신 두 개의 상한을 정한다. [EIP-2718](https://eips.ethereum.org/EIPS/eip-2718)

- `maxFeePerGas`: 가스당 낼 수 있는 최대 총액
- `maxPriorityFeePerGas`: 팁의 최대치

실제 지불액은 `min(maxFeePerGas, baseFee + maxPriorityFeePerGas)`이고, 상한과의 차이는 돌려받는다. 그래서 지갑이 `maxFeePerGas`를 현재 base fee의 2배 정도로 넉넉하게 잡아도 사용자는 손해를 보지 않는다. 과다 지불 문제가 구조적으로 줄어든 이유다.

## 메인넷에서 직접 확인한 것

스펙만 읽어서는 감이 오지 않아, 공개 RPC(`ethereum-rpc.publicnode.com`)에 JSON-RPC 요청을 보내 2026년 12월 1일 기준 최신 블록을 조회했다.

```bash
curl -s -X POST https://ethereum-rpc.publicnode.com \
  -H 'content-type: application/json' \
  --data '{"jsonrpc":"2.0","id":1,"method":"eth_getBlockByNumber","params":["latest",false]}'
```

조회한 블록 #26,534,116의 `gasLimit`은 60,000,000, `gasUsed`는 34,807,867, `baseFeePerGas`는 60,713,168 wei(약 0.061 gwei)였다. London 당시 gas limit은 30M이었는데, 이후 검증자들의 투표로 올라 지금은 60M이다. target이 limit의 절반이라는 구조는 그대로다.

다음으로 `eth_feeHistory`로 연속된 블록의 base fee와 사용률을 가져와 위 공식에 넣어 봤다. 예를 들어 base fee가 58,668,651 wei이고 사용률이 65.88%였던 블록 다음 블록의 base fee를 공식으로 계산하면 약 60,997,000 wei가 나온다. 실제 값은 60,997,960 wei였다. 차이는 사용률을 소수로 반올림해서 생긴 것이었다. 몇 분 뒤 다시 조회한 다섯 블록에서 공식과 같은 정수 연산으로 계산하니, 다섯 블록 모두 wei 단위까지 정확히 일치했다. 사용률이 50%보다 낮았던 블록 뒤에는 base fee가 조금씩 내려간 것도 확인했다.

```text
baseFee 56,497,117  사용률 0.4494 → 계산 55,782,833 / 실제 55,782,833
baseFee 55,782,833  사용률 0.4062 → 계산 54,474,942 / 실제 54,474,942
```

트랜잭션 타입도 세어 봤다. 최근 16개 블록에 들어간 4,861건 중 `0x02`(EIP-1559)가 3,838건으로 약 79%였다. 레거시 `0x00`이 약 18%로 여전히 남아 있었고, EIP-7702의 `0x04`가 약 2%, blob을 담는 EIP-4844의 `0x03`이 약 1%였다. 레거시 트랜잭션은 `gasPrice`가 max fee이자 max priority fee로 해석되기 때문에 지금도 쓸 수 있다.

같은 `feeHistory`에서 50퍼센타일 팁은 0.01 gwei 정도였다. base fee에 비해 팁이 작다는 것은, 블록이 target 근처에서 운영되는 평소에는 블록에 들어가기 위한 경쟁이 거의 없다는 뜻으로 읽었다.

이 조회는 한 시점의 짧은 구간만 본 것이다. 혼잡한 시기에는 사용률과 팁 분포가 크게 달라질 수 있으므로, 이 숫자를 평균적인 상태라고 일반화하지는 않았다.

## 어디에서 쓰이고 있을까?

가장 쉽게 볼 수 있는 곳은 지갑의 수수료 화면이다. "낮음·보통·빠름" 같은 선택지는 결국 `maxPriorityFeePerGas`를 고르는 것이고, `maxFeePerGas`는 base fee를 기준으로 자동으로 정해진다.

컨트랙트에서도 EIP-3198로 추가된 `BASEFEE` 옵코드를 통해 `block.basefee`를 읽을 수 있다. 가스비 환급이나 자동 실행 보상을 계산할 때 쓰인다. [EIP-3198](https://eips.ethereum.org/EIPS/eip-3198)

또 `feeHistory` 응답에는 `baseFeePerBlobGas`가 함께 있었다. EIP-4844의 blob도 사용량이 target을 넘으면 가격이 오르는, EIP-1559와 비슷한 별도 수수료 시장을 가진다. 주요 L2도 L2 실행 가스에 같은 방식의 base fee를 쓴다. EIP-1559가 이후 수수료 설계의 기본 틀이 된 셈이다. [EIP-4844](https://eips.ethereum.org/EIPS/eip-4844)

## 개발할 때 주의할 점

컨트랙트에서 `tx.gasprice`를 쓸 때는 의미가 바뀌었다는 점을 알아야 한다. Type 2 트랜잭션에서 이 값은 실제로 낸 가격이므로, 사용자가 priority fee를 높게 잡으면 커진다. `gasleft() * tx.gasprice`로 가스비를 환급해 주는 컨트랙트라면 환급액에 상한을 두지 않을 때 비용을 부풀리는 악용이 가능하다.

또 `maxFeePerGas`가 base fee보다 낮으면 트랜잭션은 블록에 들어가지 못하고 멤풀에 남는다. 서명할 때의 base fee만 보고 상한을 빠듯하게 잡으면 트랜잭션이 멈춘 것처럼 보이는 원인이 된다.

마지막으로 EIP-1559는 블록에 들어가기 위한 경쟁을 줄였을 뿐, 트랜잭션 순서를 둘러싼 경쟁(MEV)까지 없앤 것은 아니다. 그 경쟁은 priority fee와 블록 빌더 시장으로 옮겨 갔다.

## 정리와 다음에 확인할 것

EIP-1559를 공부하며 "가격을 사용자가 맞히게 하지 말고 프로토콜이 제시하자"는 생각이 사용자 경험과 인센티브를 함께 바꿨다는 것을 이해했다. 실제 블록을 조회해 공식이 wei 단위까지 맞는 것을 확인하니, 지갑 화면의 두 칸이 어떤 계산으로 이어지는지 설명할 수 있게 됐다.

이번에는 평소 상태의 짧은 구간만 봤다. 다음에는 NFT 민팅처럼 수요가 몰린 시점의 블록을 골라 base fee가 몇 블록에 걸쳐 어떻게 올라가는지, 같은 시점의 팁 분포는 어떻게 달라지는지 비교해 보고 싶다.

## 참고 자료

- [EIP-1559: Fee market change for ETH 1.0 chain](https://eips.ethereum.org/EIPS/eip-1559)
- [EIP-2718: Typed Transaction Envelope](https://eips.ethereum.org/EIPS/eip-2718)
- [EIP-3198: BASEFEE opcode](https://eips.ethereum.org/EIPS/eip-3198)
- [EIP-4844: Shard Blob Transactions](https://eips.ethereum.org/EIPS/eip-4844)
- [Ethereum JSON-RPC API — eth_feeHistory](https://ethereum.org/en/developers/docs/apis/json-rpc/)
