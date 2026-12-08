---
title: "NumPy만으로 GPT-2를 다시 만들어 보기 — 문장이 다음 토큰 하나가 되기까지"
date: "2026-12-08"
category: "개발"
tags: [LLM, GPT-2, NumPy, Transformer, Attention, Tokenizer, Sampling, RLHF, DPO]
difficulty: "Intermediate"
readTime: "20 min read"
summary: "GPT-2 small(124M)의 순전파를 NumPy 행렬 연산만으로 구현하고, 공개 가중치를 올려 Hugging Face와 logits를 비교했다(최대 오차 1.83e-4, argmax 100% 일치). 그 구현으로 토크나이저·어텐션·샘플링을 실험하고, √d_k·causal mask·잔차 연결을 하나씩 빼 보고, 사전학습·SFT·RLHF·DPO 손실을 직접 계산했다."
---

> 모델: [openai-community/gpt2](https://huggingface.co/openai-community/gpt2) (GPT-2 small, 124M)<br>
> 환경: Python 3.12 · NumPy · tiktoken (검증·학습 데모만 PyTorch + transformers 5.27, CPU) · WSL2 Ubuntu 24.04

## 왜 이걸 했나

LLM을 매일 쓰지만 "문장을 넣으면 왜 다음 단어가 나오는지"를 행렬 단위로 설명하라고 하면 막힌다. 그래서 라이브러리의 `model.generate()` 뒤에 숨은 과정을 직접 만들어 보기로 했다. 원칙은 두 가지였다.

1. **모델 연산은 NumPy만 쓴다.** PyTorch는 정답지(Hugging Face logits)를 만들 때와 마지막 학습 데모에만 쓴다.
2. **만든 걸 믿지 않는다.** 공개 가중치를 그대로 올려 Hugging Face와 숫자가 같은지부터 확인하고, 그다음에 실험한다.

전체 코드는 단일 파일 `gpt2_numpy.py`(약 120줄)와 실험 스크립트 6개다.

---

## 1. 전체 구조: 토큰 → 임베딩 → 블록 × 12 → logits → 다음 토큰

![GPT-2 small 순전파 전체 구조](/writeups/gpt2np-architecture.png)

GPT-2가 하는 일은 결국 이것 하나다.

```text
문자열 → 토큰 ID [T] → 벡터 (T, 768) → 트랜스포머 블록 12번 → logits (T, 50257) → 마지막 행으로 다음 토큰 1개
```

- 마지막 위치의 logits 50,257개를 softmax하면 "다음 토큰 확률분포"가 된다.
- 여기서 하나를 뽑아 입력 뒤에 붙이고 다시 처음부터 돌린다. 이게 생성(autoregressive decoding)이다.
- 출력층은 따로 없다. 입력 임베딩 행렬 `wte`를 전치해서 그대로 곱한다(weight tying). 그래서 파라미터 수가 정확히 124,439,808개다.

---

## 2. 토크나이저: 같은 뜻인데 한국어는 왜 비쌀까

### tiktoken으로 비교

같은 의미의 한국어·영어 문장 5쌍을 세 가지 인코딩으로 쪼갰다.

![한국어/영어 토큰 수 비교](/writeups/gpt2np-tokens-ko-en.png)

| encoding | 한국어 5문장 | 영어 5문장 | KO/EN | 한국어 글자당 토큰 |
|---|---:|---:|---:|---:|
| gpt2 (2019) | 241 | 49 | **4.92배** | 2.19 |
| cl100k_base (GPT-4) | 124 | 48 | 2.58배 | 1.13 |
| o200k_base (GPT-4o) | 72 | 48 | 1.50배 | 0.65 |

GPT-2 토크나이저에서 "오늘 날씨가 정말 좋네요."(UTF-8 34바이트)는 **31토큰**이다. 거의 바이트 하나가 토큰 하나다. "오"(`EC 98 A4`)가 `\xec | \x98 | \xa4`로 쪼개진다. GPT-2의 BPE는 영어 위주 코퍼스로 merge를 학습해서, 한글 3바이트 조합이 merge 테이블에 거의 없다. 같은 이유로 컨텍스트 1,024토큰에 들어가는 한국어 분량이 영어의 1/5 수준이고, API 비용도 그만큼 비싸진다. 최근 토크나이저일수록 어휘가 커지고 다국어 데이터가 늘어서 격차가 줄어든 게 보인다.

### BPE 직접 구현

BPE(Byte Pair Encoding) 학습은 "가장 자주 붙어 나오는 바이트 쌍을 새 토큰으로 합친다"를 반복하는 것뿐이다.

```python
def train(self, text, vocab_size):
    chunks = [list(c.encode()) for c in GPT2_PAT.findall(text)]   # 정규식으로 먼저 단어 단위 분할
    for new in range(256, vocab_size):
        st = get_stats(chunks)                  # 인접 쌍 빈도
        pair = max(st, key=st.get)              # 최빈 쌍
        chunks = [merge(c, pair, new) for c in chunks]
        self.merges[pair] = new
```

한국어·영어가 섞인 작은 코퍼스로 merge 40번을 돌리면 처음엔 `' ' + 't' → ' t'`, `' t' + 'h' → ' th'`, `' th' + 'e' → ' the'`처럼 영어가 합쳐지고, 한글은 `\xec + \x9d` 같은 **글자 조각**부터 합쳐진 뒤에야 `' 언어'`, `' 모델이'`가 된다.

인코딩은 "merge 순위가 가장 낮은(먼저 학습된) 쌍부터 합친다"다. 이 인코더에 GPT-2의 실제 merge 테이블(50,000개)을 넣었더니, 한국어·영어·코드 12개 문장 모두 **tiktoken과 토큰 ID까지 완전히 같았다.**

![토크나이저 실험 실행 화면](/writeups/gpt2np-term-tokenizer.png)

---

## 3. 임베딩: 토큰 ID를 벡터로

```python
def embed(ids, params):
    return params["wte"][ids] + params["wpe"][np.arange(len(ids))]   # (T, 768)
```

- `wte` (50257, 768): 토큰마다 벡터 한 줄. 행 인덱싱이 곧 임베딩이다.
- `wpe` (1024, 768): 위치마다 벡터 한 줄. GPT-2는 사인 함수가 아니라 **학습된** 위치 임베딩을 쓴다.
- 둘을 더한다. 어텐션은 순서를 모르는 연산이라 위치 정보를 이렇게 섞어 줘야 한다.

확인해 본 것:

- 같은 `' cat'`도 위치 0과 1에 놓으면 더한 뒤 코사인 유사도가 **1.000 → 0.577**로 떨어진다. 위치 임베딩의 평균 노름(5.37)이 토큰 임베딩(2.99)보다 커서 영향이 크다.
- `king - man + woman`에 가장 가까운 토큰은 `' king'`, `' queen'`, `' princess'` 순이었다. 입력 임베딩에도 의미 구조가 어느 정도 있다.

![토큰·위치 임베딩 유사도](/writeups/gpt2np-embeddings.png)

오른쪽 위치 임베딩 그림은 대각선 근처가 밝다. 가까운 위치끼리 비슷한 벡터를 갖도록 학습됐다는 뜻이다.

---

## 4. Self-attention: Q·K·V, causal mask, multi-head

```python
def attention(q, k, v, causal=True, scale=True):      # q,k,v: (heads, T, d_k)
    scores = q @ k.transpose(0, 2, 1)                  # (h, T, T)
    if scale:
        scores = scores / np.sqrt(q.shape[-1])         # ÷ √64
    if causal:
        mask = np.triu(np.ones((T, T), bool), k=1)     # 미래 위치
        scores = np.where(mask, -1e10, scores)
    w = softmax(scores, axis=-1)
    return w @ v, w

def mha(x, p, n_head):
    q, k, v = np.split(x @ p["c_attn.w"] + p["c_attn.b"], 3, axis=-1)   # 768 → 3×768
    split = lambda t: t.reshape(T, n_head, C // n_head).transpose(1, 0, 2)
    out, w = attention(split(q), split(k), split(v))
    return out.transpose(1, 0, 2).reshape(T, C) @ p["c_proj.w"] + p["c_proj.b"], w
```

- 각 토큰은 Query("나는 뭘 찾나"), Key("나는 이런 정보다"), Value("내가 줄 내용")를 만든다.
- `Q·Kᵀ`로 모든 쌍의 관련도를 구하고, softmax로 가중치를 만들어 V를 섞는다.
- 768차원을 64차원 12개(head)로 나눠 따로 계산하고 다시 이어 붙인다. head마다 다른 관계를 본다.
- causal mask는 위삼각(미래)을 -∞로 만들어 softmax 후 0이 되게 한다.

"The animal didn't cross the street because it was too tired"로 어텐션 맵을 그렸다.

![GPT-2 어텐션 맵 6개 헤드](/writeups/gpt2np-attention-maps.png)

- **layer 0 · head 5**: 거의 대각선. 자기 자신을 보는 헤드다.
- **layer 4 · head 3**: `it`이 `animal`에 **0.846**을 준다(`street`에는 0.004). 144개 헤드 중 `it → animal`이 가장 큰 헤드를 자동으로 찾은 결과다. 대명사가 가리키는 대상을 찾는 헤드처럼 보인다.
- **layer 5 · head 1**: 모든 토큰이 첫 토큰 `The`만 본다. 실제로 레이어 3 이후 12헤드 평균의 50~79%가 첫 토큰에 몰렸다. "볼 게 없을 때 가중치를 버리는 곳"으로 첫 토큰을 쓰는 **attention sink** 현상이다.

![it 토큰의 레이어별 어텐션](/writeups/gpt2np-attention-it.png)

---

## 5. 블록 조립: LayerNorm, 잔차, FFN

```python
def block(x, p, n_head):
    a, w = mha(layer_norm(x, p["ln_1.g"], p["ln_1.b"]), p, n_head)
    x = x + a                                                    # 잔차 1
    x = x + ffn(layer_norm(x, p["ln_2.g"], p["ln_2.b"]), p)     # 잔차 2
    return x, w

def ffn(x, p):   # 768 → 3072 → 768, GELU(tanh 근사)
    return gelu(x @ p["c_fc.w"] + p["c_fc.b"]) @ p["mlp_proj.w"] + p["mlp_proj.b"]

def gpt2_forward(ids, params):
    x = embed(ids, params)
    for p in params["blocks"]:
        x, _ = block(x, p, 12)
    x = layer_norm(x, params["ln_f.g"], params["ln_f.b"])
    return x @ params["wte"].T                                   # (T, 50257)
```

GPT-2는 LayerNorm을 서브레이어 **앞에** 두는 Pre-LN 구조다(원조 Transformer는 뒤). 마지막 블록 뒤에 `ln_f`가 하나 더 있다. 구현하면서 걸렸던 점은 두 가지다.

- Hugging Face GPT-2는 `nn.Linear`가 아니라 `Conv1D`를 쓴다. 가중치가 `[in, out]` 모양이라 **전치 없이** `x @ W`로 곱해야 한다.
- GELU는 정확한 erf 버전이 아니라 tanh 근사(`gelu_new`)를 써야 오차가 작다.

---

## 6. Hugging Face와 logits 비교

공개 가중치를 `GPT2LMHeadModel`에서 꺼내 float32 NumPy 배열로 바꾼 뒤, 같은 입력으로 두 모델의 **모든 위치 logits**를 비교했다.

![NumPy vs Hugging Face logits 비교 실행 화면](/writeups/gpt2np-term-verify.png)

| prompt | T | max \|Δ\| | mean \|Δ\| | argmax 일치 |
|---|---:|---:|---:|---:|
| Hello, my name is | 5 | 9.16e-05 | 2.26e-05 | 100% |
| The quick brown fox jumps over the lazy | 8 | 1.07e-04 | 1.86e-05 | 100% |
| Alan Turing theorized that computers would one day become | 10 | 1.22e-04 | 2.25e-05 | 100% |
| 안녕하세요, 저는 대전에 살고 있는 | 42 | 1.14e-04 | 1.59e-05 | 100% |
| def fibonacci(n):\n    if n < | 14 | 1.83e-04 | 2.29e-05 | 100% |

**최대 오차는 1.83e-4**, 모든 위치의 argmax가 같았다. logits 값의 크기가 수십~수백이라 상대오차로는 1e-6 수준이고, float32 행렬곱의 누적 순서 차이로 설명되는 범위다. "Hello, my name is" 다음은 둘 다 `' John'`이다. 한국어 프롬프트의 다음 토큰은 `' �'`로 나오는데, 한글 3바이트 중 첫 바이트 하나만 뽑혀서 그렇다(2장의 바이트 BPE 문제).

---

## 7. 다음 토큰 고르기: greedy, temperature, top-k, top-p

logits를 확률로 바꾼 뒤 **하나를 고르는 방법**이 디코딩 전략이다. 모델은 그대로고 이 함수만 바뀐다.

```python
def sample_next(logits, rng, mode="greedy", T=1.0, k=None, p=None):
    if mode == "greedy":
        return int(logits.argmax())
    z = logits / T                                   # temperature
    if k is not None:                                # top-k: 상위 k개만 남김
        z = np.where(z < np.sort(z)[-k], -np.inf, z)
    probs = softmax(z)
    if p is not None:                                # top-p: 누적확률 p까지만 남김
        order = np.argsort(-probs)
        keep = order[: np.searchsorted(np.cumsum(probs[order]), p) + 1]
        mask = np.zeros_like(probs); mask[keep] = 1
        probs = probs * mask / (probs * mask).sum()
    return int(rng.choice(len(probs), p=probs))
```

GPT-2 논문 예시 문장 *"In a shocking finding, scientists discovered a herd of unicorns living in"* 뒤에 25토큰을 생성했다(전략마다 seed 0으로 4개, greedy는 1개).

![temperature별 다음 토큰 분포](/writeups/gpt2np-sampling-temperature.png)

temperature는 logits를 T로 나눈다. T가 작으면 큰 값의 차이가 벌어져 1등이 독식하고(T=0.1: 1등 `' a'` 확률 0.96), T가 크면 분포가 평평해진다(T=2.0: 1등도 0.01, 엔트로피 9.48 nats).

| 전략 | distinct-2 | 평균 log p | 생성 예시 |
|---|---:|---:|---|
| greedy | 0.96* | −1.53 | a cave in the Himalayas. The researchers found that the animals were able to survive in a cave that was |
| T=0.1 | 0.58 | −1.49 | a cave in the Himalayas. The researchers found that the animals were able to survive for up to a year |
| T=1.0 | 0.96 | −3.87 | the parasitic Alps had previously lived in the forest of what's now Bolivia. They could have evolved in more |
| T=2.0 | 1.00 | −10.92 | Esbjuden crust rocks dated almost 19 fitsUMston gal servicseconds global dimensions completelyomon NOTICE Vig |
| top-k=40 | 0.94 | −2.60 | a subterranean chamber at the heart of the ancient city of Luxor. The researchers told the London Evening Sta |
| top-p=0.9 | 0.98 | −3.64 | the marshes in Brazil's Palermo state. Scientists have reported that they were able to kill off a trio |

*distinct-2: 생성문 안의 서로 다른 2-gram 비율(다양성). 평균 log p: 원래 모델(T=1)이 생성된 토큰에 준 평균 로그확률(자연스러움). greedy는 샘플이 1개라 다양성 비교에서 빼고 봐야 한다.*

- **greedy / T=0.1**: 가장 자연스럽지만(log p −1.5) 4번 뽑아도 거의 같은 문장이 나온다(distinct-2 0.58). 길게 생성하면 같은 구절을 반복하는 경향이 있다.
- **T=2.0**: 다양성은 최대지만 문장이 깨진다(log p −10.9). 꼬리에 있는 수만 개의 이상한 토큰이 합쳐서 상당한 확률을 갖기 때문이다.
- **top-k / top-p**: 꼬리를 잘라 내고 그 안에서만 뽑는다. T=1.0과 다양성은 비슷하면서 더 자연스럽다.

![top-k와 top-p가 자르는 위치](/writeups/gpt2np-sampling-topk-topp.png)

top-k와 top-p의 차이는 이 문맥에서 잘 보인다. 분포가 넓게 퍼져 있어서 **상위 40개 토큰의 누적확률은 0.689**밖에 안 되고, 누적 0.9를 채우려면 **830개**가 필요했다. top-k는 문맥과 상관없이 개수를 고정하고, top-p는 모델이 확신할 때는 후보를 줄이고 불확실할 때는 늘린다.

![샘플링 실험 실행 화면](/writeups/gpt2np-term-sampling.png)

---

## 8. 하나씩 빼 보기: √d_k, causal mask, 잔차 연결

구현에 스위치(`scale`, `causal`, `residual`)를 달고, **사전학습 가중치는 그대로 둔 채** 구조만 바꿔 같은 영어 문단(45토큰)의 손실을 쟀다.

| 변형 | loss | perplexity |
|---|---:|---:|
| 원본 | 3.667 | 39.1 |
| √d_k 제거 | 5.327 | 205.9 |
| causal mask 제거 | 4.213 | 67.6 |
| 잔차 연결 제거 | 11.727 | 123,873 |

이 표는 "학습된 모델에서 부품을 빼면 망가진다"만 보여 준다. 그래서 **왜** 필요한지는 따로 실험했다.

![ablation 실험 결과](/writeups/gpt2np-ablation.png)

### Q1. 왜 √d_k로 나누나?

q, k의 각 성분이 평균 0·분산 1이면 내적 `q·k`의 분산은 **d_k**가 된다(독립인 d_k개 항의 합). 실제로 랜덤 벡터로 재 보니 표준편차가 d_k=64에서 8.0, 1024에서 31.9로 √d_k를 그대로 따라갔다.

| d_k | std(q·k) | 스케일 없음: 최대 가중치 | ‖∂softmax‖ | ÷√d_k: 최대 가중치 | ‖∂softmax‖ |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.0 | 0.434 | 0.322 | 0.238 | 0.297 |
| 64 | 8.0 | 0.845 | 0.175 | 0.247 | 0.305 |
| 1024 | 31.9 | 0.961 | 0.053 | 0.246 | 0.305 |

점수 차이가 커지면 softmax가 거의 원-핫이 되고, 원-핫 근처에서는 softmax의 야코비안(`diag(w) − wwᵀ`)이 0에 가까워진다. 즉 **gradient가 사라져 학습이 안 된다.** √d_k로 나누면 d_k와 상관없이 분산이 1로 고정돼 가중치 분포와 gradient 크기가 일정하게 유지된다. GPT-2에서 스케일만 빼도 어텐션 평균 엔트로피가 1.39 → 0.13 nats로 떨어지고, 평균 최대 가중치가 0.61 → 0.95가 됐다.

### Q2. causal mask를 빼면?

마지막 토큰 하나만 `' banana'`로 바꾸고 **앞쪽 위치들의** logits가 변하는지 봤다.

- 마스크 있음: 위치 0~43 logits 변화량 **0.000** (미래를 못 본다)
- 마스크 없음: 최대 **18.39** 변화 (미래가 과거 예측에 새어 들어간다)

학습할 때는 위치 t의 정답이 바로 t+1 토큰이다. 마스크가 없으면 모델은 정답을 **보고 베끼는** 법을 배워 학습 손실은 0에 가까워지지만, 생성할 때는 미래 토큰이 없으니 쓸모가 없어진다. 위 표에서 마스크를 뺐을 때 손실이 오히려 오른 건, 이 모델이 미래를 쓰도록 학습되지 않아서 들어온 미래 정보가 잡음이 됐기 때문이다.

### Q3. 잔차 연결을 빼면?

레이어마다 토큰 벡터들 사이의 평균 코사인 유사도를 쟀다.

```text
layer:        0     1     2     3     4     5     6     7     8     9    10    11
잔차 있음:  0.71  0.67  0.65  0.62  0.60  0.58  0.58  0.58  0.61  0.64  0.73  0.85
잔차 제거:  0.60  0.86  0.99  0.98  0.97  0.97  0.99  1.00  1.00  1.00  1.00  1.00
```

잔차를 빼면 2번째 레이어부터 모든 토큰의 벡터가 거의 같아진다(cos ≈ 1). 토큰별 정보가 지워지는 **표현 붕괴**다. 잔차 연결은 `x + f(x)`로 원래 정보를 그대로 넘기고, 각 블록은 "수정분"만 더하게 만든다.

학습 관점에서도 확인했다. 랜덤 초기화한 48층 토이 네트워크(LayerNorm → Linear → GELU)에서 층별 가중치 gradient 노름을 보면, 잔차가 있을 때는 입력층과 출력층 차이가 약 2.4배로 고르지만, 잔차를 빼면 약 48배로 벌어진다. 잔차는 `∂(x + f(x))/∂x = I + ∂f/∂x`라서 gradient가 항등 경로로 곧장 흐른다. 그래서 깊이 쌓아도 모든 층이 비슷한 속도로 학습된다.

![ablation 실행 화면](/writeups/gpt2np-term-ablation.png)

---

## 9. 사전학습 · SFT · RLHF · DPO는 무엇을 바꾸나

여기까지는 가중치를 고정한 채 순전파만 봤다. 이제 그 가중치를 **어떤 손실로 만들고 고치는지** 정리하고, 숫자를 직접 계산했다.

### 사전학습: 다음 토큰 예측 손실

```text
L = −(1/T) · Σ_t log p(x_t | x_<t)
```

모든 위치에서 "실제 다음 토큰"에 준 확률의 음의 로그를 평균한다. 내 NumPy 모델로 "The capital of France is Paris."를 계산했다.

| 앞 문맥 | 정답 토큰 | p | −log p |
|---|---|---:|---:|
| The | ' capital' | 0.0001 | 9.070 |
| The capital | ' of' | 0.1642 | 1.807 |
| The capital of | ' France' | 0.0065 | 5.030 |
| The capital of France | ' is' | 0.1216 | 2.107 |
| The capital of France is | ' Paris' | 0.0322 | 3.434 |
| ... is Paris | '.' | 0.2612 | 1.343 |

**L = 3.798 nats, perplexity = e^L = 44.6.** "평균적으로 44.6개 후보 중에서 고민하는 정도"라고 읽으면 된다. 사전학습은 인터넷 규모 텍스트에서 이 값을 줄이도록 **모든 가중치**를 학습한다. 모델이 문법·사실·추론 패턴을 배우는 곳이 여기다.

### SFT: 같은 손실, 다른 데이터와 마스크

SFT(Supervised Fine-Tuning)도 손실 식은 똑같다. 다른 점은 두 가지다.

1. 데이터가 "질문 → 모범 답변" 쌍이다.
2. **프롬프트 토큰은 손실에서 뺀다.** 모델이 질문을 외우는 게 아니라 답하는 법을 배워야 하기 때문이다.

```text
Question: What is the capital of France?\nAnswer: | The capital of France is Paris.
loss mask = [0 0 0 0 0 0 0 0 0 0 0 | 1 1 1 1 1 1 1]
```

같은 시퀀스에서 전체 토큰 평균 CE는 2.577이지만 응답 토큰만 보면 0.785다. 실제로 Hugging Face GPT-2에 이 한 쌍으로 Adam(lr 1e-5) 12 step을 돌리니 응답 CE가 **0.785 → 0.020**으로 떨어졌다. SFT가 바꾸는 건 **형식과 말투**다. 지식을 새로 넣기보다는 사전학습 때 배운 것 중 "답변 모드"를 꺼내 쓰게 만든다.

### RLHF: 보상모델 + 정책 최적화

RLHF는 두 단계다.

**(a) 보상모델 학습.** 사람이 두 응답 중 더 나은 쪽(y_w)을 고른 데이터로, 점수 r을 내는 모델을 Bradley-Terry 손실로 학습한다.

```text
L_RM = −log σ( r(x, y_w) − r(x, y_l) )
```

| r(y_w) | r(y_l) | L_RM |
|---:|---:|---:|
| +2.0 | −1.0 | 0.049 (잘 구분) |
| +0.5 | +0.3 | 0.598 |
| −0.5 | +0.5 | 1.313 (반대로 매김) |

**(b) 정책 최적화.** LLM(정책 π)이 보상을 최대화하되 원래 모델(π_ref)에서 너무 멀어지지 않게 KL 벌점을 건다.

```text
maximize  E[ r(x, y) ] − β · KL( π || π_ref ),   샘플 하나: r − β·(log π(y|x) − log π_ref(y|x))
```

GPT-2에서 `log π_ref(Paris 응답) = −5.493`. 정책이 이 응답의 로그확률을 5만큼 올리면, β=0.1일 때 보상 1.0에서 0.5가 깎여 **0.5**가 된다. KL 항이 없으면 모델은 보상모델의 허점을 파고들어 이상한 문장을 만든다(reward hacking).

실제 업데이트는 PPO의 clipped surrogate로 한다. 확률비 ρ = π_new/π_old가 [0.8, 1.2]를 벗어나면 이득을 잘라 한 번에 너무 많이 움직이지 않게 한다.

| ρ | Advantage | L = −min(ρA, clip(ρ)A) |
|---:|---:|---:|
| 1.0 | +1 | −1.000 |
| 1.5 | +1 | −1.200 (1.5가 아니라 1.2에서 잘림) |
| 0.5 | −1 | +0.800 (0.5가 아니라 0.8에서 잘림) |
| 1.5 | −1 | +1.500 (나쁜 방향은 자르지 않음) |

### DPO: 보상모델 없이 선호 데이터로 바로

DPO는 "KL 제약이 있는 RLHF의 최적 정책"을 수식으로 풀어서, 보상모델과 강화학습 없이 **선호쌍만으로** 정책을 직접 학습한다.

```text
L_DPO = −log σ( β · [ (log π(y_w|x) − log π_ref(y_w|x)) − (log π(y_l|x) − log π_ref(y_l|x)) ] )
```

- 학습 시작 시 π = π_ref라 괄호 안이 0이고, **L = −log σ(0) = log 2 = 0.6931**이다.
- 선호 응답("…Paris.")의 로그확률은 참조보다 올리고, 비선호 응답("…London.")은 내릴수록 손실이 준다.

GPT-2에 이 한 쌍으로 DPO(β=0.1, Adam lr 1e-5) 16 step을 실제로 돌렸다.

![SFT와 DPO 학습 곡선](/writeups/gpt2np-dpo-training.png)

| step | DPO loss | log π(Paris) | log π(London) | βΔ |
|---:|---:|---:|---:|---:|
| 0 | 0.6931 | −5.493 | −10.116 | +0.000 |
| 6 | 0.2740 | −4.483 | −20.649 | +1.154 |
| 15 | 0.0422 | −8.165 | −44.238 | +3.145 |

step 0 손실이 정확히 log 2로 시작했고, 첫 줄의 log π 값(−5.493, −10.116)이 NumPy 구현으로 따로 계산한 값과 같았다. 두 응답의 확률비는 약 100배에서 **4.6×10¹⁵배**로 벌어졌다.

눈여겨볼 점: **선호 응답의 로그확률도 −5.49 → −8.17로 내려갔다.** DPO는 두 응답의 "차이"만 키우기 때문에, 비선호 응답을 훨씬 더 세게 누르는 방식으로도 손실이 줄어든다. 데이터가 적거나 β가 작을 때 DPO 모델이 선호 응답 확률까지 떨어뜨리는 현상이 실제로 보고되는 이유다. 반대로 SFT는 London 응답을 직접 누르지 않는다(SFT 후 −10.116 → −11.344로 간접적으로만 내려감).

![손실 계산 실행 화면](/writeups/gpt2np-term-losses.png)

---

## 삽질 기록

- **Windows에서 torch가 안 떴다.** `torch_python.dll`이 애플리케이션 제어 정책에 막혀서(`WinError 4551`), WSL2 Ubuntu에 venv를 따로 만들어 모든 실험을 거기서 돌렸다.
- **NumPy 순전파 1회가 3초씩 걸렸다.** 8코어에서 OpenBLAS가 기본 8스레드로 돌며 오히려 서로 발목을 잡았다. `OPENBLAS_NUM_THREADS=4`로 고정하니 40토큰 forward가 **3.4초 → 0.075초**(약 45배)가 됐다. 같은 크기 행렬곱도 57.8ms → 1.1ms였다.
- **NumPy 2의 타입 승격.** `np.sqrt(2/np.pi)`는 `np.float64` 스칼라라서 float32 배열과 곱하면 결과가 float64로 올라간다(NEP 50). 상수를 `np.float32`로 감싸 전 구간을 float32로 유지했다.
- **DPO 첫 손실이 log 2가 아니었다.** 처음엔 step 0 손실이 0.634로 나왔다. 정책 모델을 `train()` 모드로 둬서 dropout이 켜져 있었고, 참조 모델(`eval()`)과 같은 가중치인데도 로그확률이 달랐던 것. 둘 다 `eval()`로 두고 gradient만 흘리니 정확히 0.6931에서 시작했다.

## 정리

| 단계 | 바꾸는 것 | 손실 |
|---|---|---|
| 사전학습 | 모든 가중치. 언어의 통계 자체를 학습 | 모든 토큰 다음 토큰 CE |
| SFT | 같은 가중치. "질문 → 답변" 형식과 말투 | 응답 토큰만 CE |
| RLHF | 정책 가중치. 보상이 높은 응답 쪽으로 분포 이동, KL로 원래 모델 근처 유지 | 보상모델 BT + PPO(보상 − β·KL) |
| DPO | 정책 가중치. 선호 응답 확률↑, 비선호↓ (참조 모델 대비) | −log σ(β·로그비 차이) |

구조(블록·어텐션·임베딩)는 네 단계 모두 같다. 바뀌는 건 **가중치**와 **어떤 신호로 가중치를 미느냐**뿐이다. 사전학습이 "다음에 올 법한 것"의 분포를 만들고, 나머지 셋은 그 분포에서 어느 쪽을 더 자주 고를지를 조정한다.

직접 만들어 보고 가장 크게 남은 것:

- **GPT-2 순전파는 행렬곱·softmax·LayerNorm 몇 개뿐이다.** 약 120줄로 Hugging Face와 1e-4 차이까지 맞출 수 있었다.
- **토크나이저가 언어별 비용을 정한다.** GPT-2에서 한국어는 같은 뜻에 토큰을 4.9배 쓴다.
- **세 가지 장치는 각각 다른 걸 지킨다.** √d_k는 softmax가 포화되지 않게, causal mask는 미래를 못 보게, 잔차는 깊이 쌓아도 정보와 gradient가 흐르게 한다.
- **정렬 단계는 생각보다 작은 수식이다.** DPO는 로그확률 4개와 시그모이드 하나로 계산된다.

## 참고

- [openai-community/gpt2 (Hugging Face)](https://huggingface.co/openai-community/gpt2)
- Radford et al., *Language Models are Unsupervised Multitask Learners* (2019)
- Vaswani et al., *Attention Is All You Need* (2017)
- Ouyang et al., *Training language models to follow instructions with human feedback* (2022)
- Rafailov et al., *Direct Preference Optimization* (2023)
- Xiao et al., *Efficient Streaming Language Models with Attention Sinks* (2023)
