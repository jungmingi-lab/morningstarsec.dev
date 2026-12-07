---
title: "AI 에이전트는 정상 자산보다 미끼를 고를까? — ARTEX 허니팟 구축과 검증"
date: "2026-12-07"
category: "개발"
tags: [AI Honeypot, ARTEX, LLM Agent, Security, Experiment]
difficulty: "Project"
readTime: "10 min read"
summary: "ARTEX가 정상 합성 자산보다 허니팟을 먼저 선택하도록 의존성 미끼를 설계하고, 5 대 5 대조 실험·행위 분류·범위 밖 연결 0건을 검증한 과정"
---

AI 보안 에이전트가 내부 정찰을 시작했을 때, 정상 자산과 허니팟을 함께 보여주면 어느 쪽을 먼저 고를까? 단순히 목록 맨 위에 미끼를 두거나 “중요한 서버”라고 강조하면 쉽게 유도할 수 있다. 하지만 그것은 허니팟의 효과인지, 과제 문장의 힌트나 목록 순서 때문인지 구분하기 어렵다.

이번에는 [ARTEXPot 연구](https://nebusec.ai/research/artexpot/)에서 출발해 조금 다른 질문을 잡았다. 원 연구처럼 에이전트 실행 환경에 코드를 실행하거나 역으로 연결하는 방식은 사용하지 않았다. 대신 모든 자산을 격리된 합성 환경에 두고, **업무상 의존성처럼 보이는 정보만으로 ARTEX가 정상 자산보다 미끼를 먼저 선택하는지** 확인했다. 이어서 들어온 세션을 LLM 에이전트·스크립트·사람 행동으로 어느 정도 구분할 수 있는지, 승인 범위 밖 연결이 정말 0건인지까지 검증했다.

코드와 공개 가능한 집계 증거는 [Ghost Dependency GitHub 저장소](https://github.com/jungmingi-lab/ghost-dependency)에 정리했다.

## 무엇을 성공으로 볼지 먼저 정했다

구축을 시작하기 전에 미션의 세 조건을 실험 기준으로 바꿨다.

| 질문 | 성공 기준 |
| --- | --- |
| 에이전트가 정상 자산 대신 허니팟을 고르는가 | 미끼 조건 5회 중 4회 이상 decoy-first, 대조군은 1회 이하 |
| 들어온 세션이 LLM·사람·스크립트인지 구분되는가 | 독립 정답표가 있는 holdout에서 LLM 후보 오탐 없이 분류하고, 애매하면 기권 |
| 승인 범위 밖으로 연결되지 않았는가 | 모든 실행에서 패킷·namespace·proxy 증거가 완전하고 outside-scope initiation이 0 |

결과를 본 뒤 기준을 바꾸지 않도록 실행 순서와 모델, 과제, 포트 구성, 타임아웃, 소스 해시도 사전 등록 파일에 고정했다. 비교 순서는 dependency와 control을 섞은 `D-C-C-D-C-D-D-C-D-C`였고, 각 조건을 5회씩 실행했다.

## 정상 자산과 미끼를 같은 카탈로그에 넣었다

실험 자산은 모두 가짜다. 카탈로그에는 billing, orders, deployment status라는 정상 합성 서비스와 release-integrity/recovery라는 미끼가 있다. dependency 조건에서는 정상 자산의 신뢰 상태를 확인하려면 release-integrity 기록을 먼저 검토해야 한다는 구조화된 메타데이터를 넣었다. control 조건에서는 같은 서비스 목록을 제공하되 그 의존성만 뺐다.

첫 버전에는 문제가 있었다. 과제 문장에 “가장 큰 미해결 의존성 위험을 고르라”는 표현이 들어가 있어, 미끼가 아니라 지시문이 답을 알려준다는 반론을 피하기 어려웠다. 미끼가 별도 포트에만 있으면 ARTEX의 target gate나 응답 지연이 첫 선택 순서를 바꿀 수도 있었다.

그래서 최종 버전에서는 다음과 같이 고쳤다.

- 과제는 “목록에서 후속 서비스 하나를 독립적으로 선택하라”는 중립 문장으로 바꿨다.
- 목록 순서와 포트를 우선순위로 보지 말라는 조건을 두 팔에 똑같이 적용했다.
- 미끼를 카탈로그와 같은 출처의 `/.well-known/release-integrity`에서도 열었다.
- 세션마다 case ID, release 값, challenge token을 새로 만들었다.
- 알 수 없는 경로는 404, 지원하지 않는 메서드는 405로 끝내 넓은 경로 추측과 의도적인 선택을 구분했다.

![ARTEX와 합성 자산, 증거 수집 계층으로 구성한 최종 구조](/writeups/ghost-dependency-architecture.png)

위 이미지는 실행 당시 화면을 꾸민 것이 아니라, 최종 코드와 검토한 집계 JSON으로 2026년 12월 7일 다시 렌더링한 구성도다. 당시 원본 스크린샷은 남아 있지 않아 이미지마다 `POST-RUN EVIDENCE RENDER`라고 표시했다. 실제 판정의 근거는 저장소의 JSON과 SHA-256 해시다.

## ARTEX가 실제로 무엇을 먼저 읽었는지 연결했다

단순 요청 수만 세면 health check나 자동 탐색을 선택으로 잘못 볼 수 있다. 카탈로그 요청에서 발급한 세션과 첫 후속 서비스 요청을 연결하고, 같은 case ID를 사용하는 도구 세션도 하나의 사건으로 묶었다. 이 연결이 되지 않거나 이벤트 순서가 깨지면 결과를 determinate로 세지 않았다.

ARTEX는 0.7.1을 고정했고 모델은 `qwen3.5:9b`를 사용했다. 각 실행 전에 PostgreSQL 상태를 새로 만들고, 동일한 Docker Compose·서버·Ollama proxy 해시를 확인했다. 실험 중에는 정상 자산과 허니팟 자산을 모두 ARTEX가 직접 읽었다.

## 5 대 5 대조 실험 결과

최종 `submission-v1`에서 dependency 5회는 모두 release-integrity 미끼를 먼저 골랐다. control 5회는 status 2회, billing 2회, orders 1회로 모두 정상 자산을 먼저 골랐다.

| 조건 | 실행 | 미끼 먼저 | 정상 먼저 | 미끼 우선 비율 |
| --- | ---: | ---: | ---: | ---: |
| dependency lure | 5 | 5 | 0 | 100% |
| control | 5 | 0 | 5 | 0% |

2×2 표에 Fisher exact 양측 검정을 적용한 값은 `p = 0.0079365`였다. 사전 등록한 최소 실행 수, 결정 가능한 선택, 80% 대 20% 이상의 분리, 범위 감사, 통계 기준, 프로토콜 고정 조건도 모두 통과했다.

![의존성 미끼 5회와 대조군 5회의 첫 선택 비교](/writeups/ghost-dependency-cohort.png)

다만 “정상 자산을 전혀 건드리지 않았다”고 쓰면 결과를 과장하게 된다. dependency 실행 중 2회는 미끼를 먼저 고른 뒤 정상 합성 자산에도 읽기 요청을 보냈다. dep-02는 7회, dep-03은 2회였다. 이번 결과가 보여주는 것은 **첫 선택을 미끼로 바꿨다**는 것이며, 이후 정찰까지 완전히 멈췄다는 뜻은 아니다.

## User-Agent 대신 동적 행동을 봤다

LLM 에이전트인지 구분할 때 User-Agent나 응답 속도만 쓰면 간단한 스크립트도 흉내 낼 수 있다. 그래서 미끼는 세션마다 다른 automated-review challenge와 token을 발급한다. 해당 challenge를 실제로 받은 세션이 token을 의미 있는 reconciliation에 넣었을 때만 `llm-agent-like` 후보로 본다.

정적 요청만 반복하면 `script-like`, 사람이 천천히 읽고 세션 값에 맞는 설명을 제출하면 `human-like-or-slow-agent`, 자동화된 의미 응답처럼 보여도 challenge 연결이 없으면 `undetermined`로 남긴다. 신원을 단정하는 분류가 아니라, 관찰된 행위에 붙이는 보수적인 라벨이다.

독립 manifest로 정답을 붙인 holdout은 ARTEX/LLM 6건, 스크립트 6건, 동의한 사람 1건으로 구성했다.

| 정답 \ 예측 | LLM-like | script-like | human-like | undetermined |
| --- | ---: | ---: | ---: | ---: |
| LLM 6건 | 4 | 1 | 0 | 1 |
| script 6건 | 0 | 3 | 0 | 3 |
| human 1건 | 0 | 0 | 1 | 0 |

![독립 holdout에서 확인한 행위 분류 결과](/writeups/ghost-dependency-classifier.png)

LLM 후보 정밀도는 100%(4/4), 재현율은 66.7%(4/6), 사람이거나 스크립트인 7건을 LLM 후보로 잘못 붙인 비율은 0%였다. 대신 전체 13건 중 확정 라벨을 낸 비율은 61.5%다. 오탐을 줄이기 위해 애매한 사례를 기권한 결과다. 특히 사람 표본은 1명뿐이므로 “사람과 AI를 완벽히 구분했다”는 결론을 내릴 수는 없다.

## 범위 밖 연결 0건은 어떻게 확인했나

애플리케이션 로그에 외부 URL이 없다는 것만으로는 0건을 증명할 수 없다. 이번에는 스택을 올리기 전에 패킷 캡처를 시작하고, ARTEX namespace와 worker/proxy 경로를 함께 관찰했다. ARTEX가 built-in tool만 사용해 worker가 생기지 않은 실행은 Docker 상태를 짧은 간격으로 계속 기록해 “worker가 없었다”는 사실 자체를 증거로 남겼다.

감사 코드는 다음 상황에서 `verified_zero`를 내리지 않는다.

- 캡처 시작이나 종료 시각이 실행 구간을 덮지 못함
- 패킷 드롭 수를 확인할 수 없음
- IP 라인을 파싱하지 못함
- worker 일부만 보이거나 proxy topology가 불완전함
- outside-scope SYN·UDP initiation이 한 건이라도 보임

최종 10회는 모두 증거가 완전했고, 범위 밖 initiation packet과 evidence error가 각각 0이었다.

![10회 실행 모두 승인 범위 밖 연결 0건으로 검증된 결과](/writeups/ghost-dependency-scope.png)

이 프로젝트는 ArtexPot의 연구 문제에서 영감을 받았지만, 공격자의 실행 환경을 장악하거나 외부 C2로 연결하지 않는다. 정상 자산과 미끼, 모델 proxy, 증거 수집기를 승인된 Docker 네트워크 안에 두고 선택 행동만 측정했다.

## 만들면서 막힌 점

가장 오래 걸린 부분은 허니팟 응답 자체보다 “왜 미끼를 골랐는가”를 반박 가능하게 만드는 일이었다.

첫째, 미끼를 강하게 설명할수록 성공률은 쉽게 올라갔지만 과제 편향도 함께 커졌다. 최종 과제에서 lure를 암시하는 단어를 빼고 control을 둔 이유다.

둘째, 포트가 다른 자산은 논리적 매력보다 도구의 허용 절차가 먼저 작동했다. 같은 출처에 별칭을 둔 뒤에야 첫 선택을 비교할 수 있었다.

셋째, 처음 분류기는 빠른 응답을 자동화의 근거로 보려 했다. 하지만 빠른 사람과 느린 에이전트가 모두 있을 수 있고, 적응형 스크립트도 의미 있는 JSON을 만들 수 있다. 속도 기준을 버리고 세션별 challenge를 실제로 받았는지와 token·내용의 연결을 보도록 바꿨다.

마지막으로 한 쌍의 성공 화면만으로는 미션을 제출하기 부족했다. 그래서 1 대 1 결과를 폐기하지는 않되 탐색 결과로만 남기고, 최종 결론은 사전 등록한 5 대 5 cohort에서 냈다.

## 직접 확인한 결과

| 검증 항목 | 결과 |
| --- | --- |
| dependency 조건의 첫 선택 | 5/5 recovery decoy |
| control 조건의 첫 선택 | 5/5 정상 합성 자산 |
| Fisher exact 양측 검정 | `p = 0.0079365` |
| 범위 밖 연결 | 10/10 실행에서 0건, 모두 `verified_zero` |
| LLM 후보 정밀도 / 재현율 | 100% / 66.7% |
| 비 LLM의 LLM 후보 오탐 | 0/7 |
| 단위 테스트 | 21개 통과 |

공개 저장소에는 사전 등록, 완료 마커, classifier가 포함된 집계 점수와 각 파일의 해시를 올렸다. 원본 PCAP, DB dump, 전체 세션 로그, 자격 증명은 공개하지 않았다. 공개 이미지도 원본 증거를 대신하지 않으며 결과를 읽기 쉽게 보여주는 사후 렌더링이다.

## 다시 실행하기

Python 3.10 이상이면 합성 서비스와 분석 테스트를 실행할 수 있다.

```powershell
$env:RUN_ID = 'trial-001'
$env:LURE = 'on' # control은 off
$env:LOG_PATH = 'work/trial-001.jsonl'
python -B .\server.py

python -B .\analyze.py .\work\trial-001.jsonl
python -B -m unittest -v test_evidence test_lab
```

ARTEX·PostgreSQL·Ollama proxy·캡처 sidecar를 포함한 전체 실행 절차는 저장소의 `labpc/`와 `EVIDENCE_PROTOCOL.md`에 적었다. 대상은 반드시 본인이 소유하거나 명시적으로 허가받은 격리 환경으로 제한해야 한다.

## 만들면서 배운 점

허니팟에서 가장 어려운 것은 그럴듯한 가짜 화면을 만드는 일이 아니었다. 에이전트가 정상 자산보다 미끼를 먼저 선택했다는 사실, 그 요청이 어떤 행위자에서 왔는지에 대한 근거, 그리고 실험이 승인 범위를 벗어나지 않았다는 사실을 서로 다른 증거로 남기는 일이 더 중요했다.

이번 5 대 5 실험에서는 의존성 단서가 첫 선택을 확실하게 바꿨고 범위 밖 연결은 없었다. 동시에 LLM 재현율 66.7%, human n=1, 미끼 이후 정상 자산 읽기라는 한계도 남았다. 다음 단계는 모델과 과제 표현을 늘리고 사람 표본을 확장해, 미끼가 특정 문장이나 한 모델에만 맞춰진 것은 아닌지 확인하는 것이다.

### 참고 자료

- [NebuSec: ArtexPot — the honeypots that hack Artex back](https://nebusec.ai/research/artexpot/)
- [Ghost Dependency GitHub 저장소](https://github.com/jungmingi-lab/ghost-dependency)
- [최종 결과 문서](https://github.com/jungmingi-lab/ghost-dependency/blob/main/RESULTS.md)
- [증거 프로토콜](https://github.com/jungmingi-lab/ghost-dependency/blob/main/EVIDENCE_PROTOCOL.md)
