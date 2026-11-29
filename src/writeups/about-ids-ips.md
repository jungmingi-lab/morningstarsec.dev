---
title: "IDS/IPS 입문: 동작 원리부터 Suricata 실습까지"
date: "2026-11-29"
category: "블로그/기술문서"
tags: [IDS, IPS, Suricata, Snort, 네트워크보안]
difficulty: "Beginner"
readTime: "11 min read"
summary: "IDS와 IPS의 동작 원리와 유형, 탐지와 차단의 차이, 장단점과 실무 활용을 정리하고, Suricata로 탐지 룰을 작성해 ping을 탐지·차단해 본 실습 과정을 기록했다."
---

네트워크 보안을 공부하면서 방화벽 다음으로 자주 마주친 개념이 IDS와 IPS였다. 이름이 비슷하고 하는 일도 겹쳐 보여서 처음에는 둘을 자주 헷갈렸다. 이번 글에서는 IDS와 IPS가 무엇인지, 어떻게 동작하고 어떤 유형이 있으며, 둘이 정확히 무엇이 다른지, 그리고 장단점과 실무 활용까지 정리했다. 마지막에는 오픈소스 IDS/IPS인 Suricata로 간단한 룰을 작성해 ping을 직접 탐지하고 차단해 봤다.

## IDS란 무엇인가?

IDS는 'Intrusion Detection System'의 약자로, 우리말로는 '침입 탐지 시스템'이다. 이름 그대로 침입을 **탐지(detect)하고 경보(alert)하는 것까지가 IDS의 역할**이며, 공격을 직접 **차단(block)하지는 않는다**. 이 '막지 않는다'는 점이 뒤에서 다룰 IPS와의 가장 큰 차이다.

내가 참고한 [IBM: What is an IDS?](https://www.ibm.com/think/topics/intrusion-detection-system) 문서에서도 IDS는 혼자서는 위협을 막지 못하기 때문에, 요즘은 보통 IPS에 통합되어 쓰인다고 설명한다.

조금 더 풀어 정리하면 이렇다.

- **무엇을 보는가** — 네트워크 트래픽과 장비를 감시해 알려진 악성 행위나 의심스러운 활동, 보안 정책 위반을 찾는다.
- **어떻게 판단하는가** — 시그니처 기반(알려진 공격 패턴과 대조)과 이상 기반(정상 기준에서 벗어나는지)을 쓴다. 자세한 내용은 아래 '탐지 방식'에서 다룬다.
- **한계는 무엇인가** — 탐지만 하므로, 경보를 받은 관리자가 직접 조치해야 한다.

비유하자면 IDS는 CCTV와 도난경보기에 가깝다. 침입을 보고 경보를 울려 주지만, 문을 잠가 침입자를 막아 주지는 않는다. 그 자리에서 문을 닫아 버리는 쪽이 IPS다.

## IPS는 무엇이 다른가

IPS는 'Intrusion Prevention System', 즉 침입 방지 시스템이다. 탐지하고 경보하는 기능은 IDS와 같지만, 거기에 더해 위협을 **자동으로 차단**한다. 그래서 IDS에서 발전한 기술로 보며, 둘을 묶어 IDPS(Intrusion Detection and Prevention System)라고 부르기도 한다.

차단을 하려면 트래픽이 실제로 지나가는 길목에 끼어 있어야 한다(인라인, inline). IDS가 트래픽 사본을 받아 지켜보는 것과 달리, IPS는 트래픽이 자신을 통과하므로 악성 패킷을 즉시 버리거나 연결을 끊을 수 있다.

## 동작 원리

IDS/IPS가 패킷을 받아 경보나 차단에 이르는 과정은 대체로 다음 흐름을 따른다.

1. **수집** — 네트워크 인터페이스나 호스트에서 패킷·로그를 모은다.
2. **전처리** — 패킷을 재조립하고 프로토콜을 해석해 분석하기 좋은 형태로 만든다.
3. **탐지** — 룰·시그니처나 정상 기준과 비교해 위협 여부를 판단한다.
4. **대응** — IDS는 경보를 남기고(로그·알림), IPS는 여기에 더해 차단(패킷 폐기·연결 차단)한다.

같은 1~3단계를 거치지만, 마지막 4단계에서 IDS와 IPS가 갈라지는 셈이다.

## 탐지 방식: 시그니처 vs 이상

탐지 엔진이 '이건 공격이다'라고 판단하는 방법은 크게 두 가지다.

- **시그니처 기반(Signature-based)**: 알려진 공격의 고유한 특징(시그니처)과 트래픽을 대조한다. 정확하고 오탐이 적지만, 시그니처가 아직 없는 신종·변종 공격은 놓친다.
- **이상 기반(Anomaly-based)**: 평소 정상 트래픽으로 기준선(baseline)을 만들어 두고, 거기서 크게 벗어나는 행위를 의심한다. 알려지지 않은 공격도 잡을 수 있지만, 정상 행위를 공격으로 오인하는 오탐이 늘기 쉽다.

| 방식 | 판단 기준 | 장점 | 약점 |
| --- | --- | --- | --- |
| 시그니처 기반 | 알려진 공격 패턴과 대조 | 정확하고 오탐이 적음 | 신종 공격은 탐지 못 함 |
| 이상 기반 | 정상 기준에서의 이탈 | 신종 공격도 탐지 가능 | 오탐 많고 기준선 구축 필요 |

실제로는 이 둘을 함께 쓰는 하이브리드 방식이 많고, 프로토콜이 정해진 규칙대로 동작하는지 보는 상태 기반 프로토콜 분석(stateful protocol analysis)을 더하기도 한다.

## IDS/IPS의 유형

IDS/IPS는 '어디에 두느냐'와 '무엇을 감시하느냐'에 따라 나눈다.

- **네트워크 기반(NIDS/NIPS)**: 네트워크 길목에 두고 오가는 트래픽을 감시한다. 넓은 범위를 한 번에 보지만, 암호화된 트래픽 내부는 보기 어렵다.
- **호스트 기반(HIDS/HIPS)**: 서버나 PC 같은 개별 장비에 설치해 그 장비의 로그·파일·프로세스를 감시한다. 깊이 있게 보지만 장비마다 설치해야 한다.
- **무선 기반(WIDS/WIPS)**: 무선 랜 구간의 비인가 AP나 무선 공격을 감시한다.

배치 관점에서 보면, IDS는 보통 스위치 미러링(SPAN)이나 TAP으로 트래픽 사본을 받아 **수동으로 관찰**하고, IPS는 트래픽 경로에 **인라인으로 들어가 능동적으로 차단**한다.

## IDS와 IPS의 차이

| 구분 | IDS | IPS |
| --- | --- | --- |
| 핵심 역할 | 탐지·경보 | 탐지·경보 + 차단 |
| 배치 위치 | 미러링/TAP (경로 밖) | 인라인 (경로 위) |
| 트래픽 처리 | 사본을 관찰 | 통과시키며 검사 |
| 대응 | 관리자에게 알림 | 자동으로 패킷 폐기·연결 차단 |
| 장애 시 영향 | 네트워크 통신에 영향 없음 | 고장·과부하 시 통신 지연·중단 위험 |
| 지연(latency) | 거의 없음 | 검사하는 만큼 지연 발생 |
| 오탐의 영향 | 불필요한 경보 | 정상 트래픽까지 차단될 수 있음 |

표로 보면 차이가 분명하지만, 실제로는 둘 중 하나만 고르기보다 함께 쓰는 경우가 많다. 탐지만 필요한 구간에는 IDS를, 즉시 차단이 필요한 길목에는 IPS를 두는 식이다.

## 장점과 단점

**장점**

- 네트워크·시스템에서 일어나는 위협을 실시간으로 파악할 수 있다.
- 공격 시도 기록이 로그로 남아 사후 분석과 규제 준수(예: PCI-DSS의 침입 탐지 요건)에 활용된다.
- IPS는 사람이 개입하기 전에 자동으로 공격을 막을 수 있다.

**단점**

- 오탐(false positive)과 미탐(false negative)이 늘 과제다. 특히 이상 기반은 튜닝이 많이 필요하다.
- 암호화된(TLS) 트래픽은 내부를 보기 어려워 탐지에 한계가 있다.
- IPS는 트래픽 경로에 있으므로 성능 병목이나 장애 지점이 될 수 있다.
- 룰 업데이트와 튜닝 등 지속적인 운영 부담이 있다.

## 실무에서의 활용

- **SIEM 연동**: IDS/IPS의 경보를 SIEM으로 모아 다른 로그와 함께 상관분석하면 탐지 정확도와 대응 속도가 올라간다.
- **계층 방어(defense in depth)**: 방화벽, WAF와 함께 겹겹이 배치해 서로의 빈틈을 메운다. 방화벽이 '누구를 들여보낼지'를 본다면, IDS/IPS는 '들어온 트래픽이 수상한지'를 본다.
- **침해사고 분석**: 남은 경보와 패킷 기록은 사고가 어떻게 일어났는지 되짚는 단서가 된다.

대표적인 오픈소스로는 Snort, Suricata, Zeek(옛 Bro)가 있고, 호스트 기반으로는 OSSEC/Wazuh가 많이 쓰인다. 아래 실습에서는 멀티스레드를 지원하고 룰 문법이 Snort와 호환되는 Suricata를 골랐다.

## Suricata로 직접 실습해 보기

오픈소스 IDS/IPS인 Suricata로 'ping(ICMP) 요청을 탐지하고 차단하는' 가장 단순한 룰을 직접 돌려 봤다. 실습은 반드시 **본인이 소유한 가상머신(VM)이나 로컬 환경**에서만 해야 한다. 이번에는 WSL 위 Ubuntu(Suricata 7.0.3)에서 진행했고, 대상은 외부에 영향이 없는 루프백(`127.0.0.1`)으로 잡았다.

설치:

```bash
sudo apt install suricata -y
suricata --build-info | head   # NFQ, AF_PACKET 등 지원 기능 확인
```

### 1. IDS(alert) 모드 — 탐지만

작업 폴더를 만들고, ping 요청(ICMP type 8)을 탐지하는 룰 한 줄을 작성했다. 실습용이라 방향 제약 없이 `any -> any`로 두었다.

```bash
mkdir -p ~/suricata-lab && cd ~/suricata-lab
echo 'alert icmp any any -> any any (msg:"ICMP Ping Detected"; itype:8; sid:1000001; rev:1;)' > local.rules
```

룰 구조는 이렇다. `alert`(동작) `icmp`(프로토콜) `any any -> any any`(출발지 → 목적지) 뒤에 `msg`(경보 메시지), `itype:8`(ICMP Echo Request, 즉 ping 요청), `sid`(룰 고유 번호)가 온다.

이 룰만 로드해(`-S`) 루프백을 감시하도록 실행했다. 처음에는 기본 캡처 방식(af-packet)이 `Frame size bigger than block size` 오류로 실패했는데, 루프백은 MTU가 65536으로 매우 커서 생기는 문제였다. 캡처 방식을 libpcap(`--pcap`)으로 바꾸니 해결됐다.

```bash
sudo suricata -S local.rules --pcap=lo -l . &
sleep 8
ping -c 4 127.0.0.1
sudo pkill suricata
cat fast.log
```

결과, ping은 **4번 모두 정상 응답**했고(0% 패킷 손실), `fast.log`에는 요청 4번에 대응하는 `ICMP Ping Detected` 경보 4줄이 남았다. 끝의 `127.0.0.1:8 -> 127.0.0.1:0`에서 `:8`은 포트가 아니라 ICMP 타입 8(Echo Request)을 뜻한다.

```text
11/29/2026-16:44:51.332517  [**] [1:1000001:1] ICMP Ping Detected [**] [Classification: (null)] [Priority: 3] {ICMP} 127.0.0.1:8 -> 127.0.0.1:0
```

![Suricata IDS 모드: ping은 정상 응답(0% 손실)하고 fast.log에는 경보만 남는다](/writeups/ids-ips-alert.png)

즉 **IDS는 트래픽을 그대로 통과시키면서 "수상하다"고 경보만 남긴다.**

### 2. IPS(drop) 모드 — 탐지 + 차단

같은 룰의 `alert`를 `drop`으로 바꾸고, 트래픽이 Suricata를 통과하는 인라인 구조로 만들었다. 리눅스에서는 iptables로 패킷을 NFQUEUE에 넘기고 Suricata를 `-q` 모드로 띄운다. (WSL에는 iptables가 기본 설치돼 있지 않아 `sudo apt install iptables`로 먼저 설치했다.)

```bash
echo 'drop icmp any any -> any any (msg:"ICMP Blocked"; itype:8; sid:1000002; rev:1;)' > drop.rules
sudo suricata -c /etc/suricata/suricata.yaml -q 0 -S drop.rules -l . &
sleep 8
sudo iptables -I OUTPUT -p icmp -j NFQUEUE --queue-num 0
sudo iptables -I INPUT  -p icmp -j NFQUEUE --queue-num 0
ping -c 4 127.0.0.1
# 실습이 끝나면 iptables 규칙을 원복한다
sudo iptables -D OUTPUT -p icmp -j NFQUEUE --queue-num 0
sudo iptables -D INPUT  -p icmp -j NFQUEUE --queue-num 0
sudo pkill suricata
cat fast.log
```

이번에는 **4개 패킷이 모두 차단돼 응답이 하나도 오지 않았고(100% 패킷 손실)**, `fast.log`에는 경보가 아니라 `[Drop]`이 붙은 `ICMP Blocked` 기록이 남았다.

```text
11/29/2026-18:55:52.286612  [Drop] [**] [1:1000002:1] ICMP Blocked [**] [Classification: (null)] [Priority: 3] {ICMP} 127.0.0.1:8 -> 127.0.0.1:0
```

![Suricata IPS 모드: ping이 100% 차단되고 fast.log에 Drop 기록이 남는다](/writeups/ids-ips-drop.png)

표로만 봤던 'IDS는 탐지·경보, IPS는 탐지·경보 + 차단'의 차이가, 같은 ping·같은 룰에서 `alert` ↔ `drop` 한 단어와 인라인 배치만 바꿨을 때 **응답 정상(0% 손실) ↔ 완전 차단(100% 손실)**으로 갈리는 것으로 또렷하게 확인됐다.

## 정리

이번 글에서는 IDS와 IPS의 개념부터 동작 원리, 탐지 방식, 유형, 둘의 차이, 장단점과 실무 활용, 그리고 Suricata 실습까지 한 번에 정리했다. 핵심을 한 줄로 요약하면 **'IDS는 탐지·경보, IPS는 탐지·경보 + 차단'**이고, 둘은 경쟁 관계라기보다 계층 방어 안에서 함께 쓰이는 도구다.

개념만 읽었을 때는 추상적이던 '탐지'와 '차단'의 차이가, Suricata에서 룰 하나를 `alert`에서 `drop`으로 바꿔 보니 훨씬 또렷해졌다. 다음에는 포트 스캔(nmap) 탐지 룰이나 공개된 룰셋(ET Open 등)을 적용해, 실제 트래픽에서 어떤 경보가 나오는지 더 살펴보려 한다.

### 참고 자료

- [NIST SP 800-94: Guide to Intrusion Detection and Prevention Systems (IDPS)](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-94.pdf)
- [IBM: What is an intrusion detection system (IDS)?](https://www.ibm.com/think/topics/intrusion-detection-system)
- [IBM: What is an intrusion prevention system (IPS)?](https://www.ibm.com/think/topics/intrusion-prevention-system)
- [Check Point: IDS vs IPS](https://www.checkpoint.com/cyber-hub/network-security/what-is-an-intrusion-detection-system-ids/ids-vs-ips/)
- [Suricata User Guide](https://docs.suricata.io/)
- [Snort 공식 사이트](https://www.snort.org/)
