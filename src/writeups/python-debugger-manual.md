---
title: "파이썬 디버거 메뉴얼"
date: "2026-12-24"
category: "개발"
tags: [Python, Debugger, Manual]
difficulty: "Project"
readTime: "7 min read"
summary: "직접 만든 파이썬 디버거 debugger.py의 실행 방법과 전체 명령어, 추가 기능 history·catch·조건부 break의 사용법을 정리한 메뉴얼."
---

> 프로그램: [debugger.py](/labs/pydebugger/debugger.py) · 예제: [markup.py](/labs/pydebugger/examples/markup.py) · [recursion.py](/labs/pydebugger/examples/recursion.py) · [exceptions.py](/labs/pydebugger/examples/exceptions.py) · [테스트](/labs/pydebugger/tests/test_debugger.py)<br>
> 만든 과정과 동작 원리: [파이썬 디버거 직접 만들기](/writeups/python-debugger-from-scratch/)

`debugger.py`는 파이썬 프로그램을 원하는 곳에서 멈추고, 그 순간의 변수와 호출 스택을 살펴보는 명령줄 디버거다.
파일 하나로 되어 있고 표준 라이브러리만 사용한다.

- 필요 환경: Python 3.13 이상 (Python 3.15에서 테스트)
- 바탕: [The Debugging Book - How Debuggers Work](https://www.debuggingbook.org/html/Debugger.html)

## 1. 시작하기

### 파일 디버깅

```
python debugger.py [--no-history] 대상.py [대상의 인자...]
```

### 코드의 일부만 디버깅

```python
from debugger import Debugger

with Debugger():
    my_function()
```

### 화면 읽기

```
* 중단점 19번 줄                          ← 멈춘 이유 (step 등으로 멈추면 없음)
[line] markup.py:19 remove_html_markup    ← [이벤트] 파일:줄 함수
>   19     return out                     ← 해당 줄의 소스
(debugger)                                ← 명령 입력
```

| 이벤트 | 뜻 |
|---|---|
| `call` | 함수에 막 들어왔다 |
| `line` | 이 줄을 **실행하기 직전**이다. 이 줄의 결과는 아직 없다 |
| `return` | 함수에서 나가기 직전이다. 반환값을 함께 보여준다 |
| `exception` | 이 줄에서 예외가 발생했다 |

### 입력 규칙

- 한 글자 별명: `s` step, `n` next, `c` continue, `f` finish, `b` break, `p` print, `l` list, `w` where, `u` up, `d` down, `h` help, `q` quit
- 하나로 정해지면 앞글자만 써도 된다. 예: `unt` → `until`
- 빈 줄에서 Enter를 누르면 직전 명령을 반복한다.
- Ctrl+D는 `quit`과 같다.

## 2. 기본 명령어

### 2.1 실행 제어

| 명령 | 동작 |
|---|---|
| `step` | 다음 이벤트까지 실행. 함수 호출이면 안으로 들어간다 |
| `next` | 현재 함수의 다음 줄까지 실행. 호출된 함수는 통째로 실행한다 |
| `until [줄]` | 지정한 줄(생략하면 현재 줄)보다 **큰** 줄에 도달할 때까지 실행. 반복문을 빠져나갈 때 쓴다 |
| `finish` | 현재 함수가 반환할 때까지 실행하고 반환값을 보여준다 |
| `continue` | 다음 중단점이나 감시점까지 실행 |
| `quit` | 대상 프로그램을 중단하고 끝낸다 |

`next`, `until`, `finish` 도중에도 중단점, 감시점, 예외 감시에 걸리면 먼저 멈춘다.

### 2.2 상태 보기

| 명령 | 동작 |
|---|---|
| `print [식]` | 식의 값을 출력. 생략하면 모든 지역 변수 |
| `assign 변수=식` | 변수의 값을 바꾸고 계속 실행할 수 있다 |
| `list [함수]` | 현재 함수나 지정한 함수의 소스. `>`는 현재 줄, `#`은 중단점 |
| `where` | 호출 스택. `>`는 지금 보고 있는 프레임 |
| `up` / `down` | 호출한 쪽 / 호출된 쪽으로 시점을 옮긴다. 실행 위치는 그대로다 |
| `help [명령어]` | 도움말 |

`up`으로 옮긴 시점은 `print`, `assign`, `list`, `history`에 적용된다.

```
(debugger) where
  #2 <module>  exceptions.py:20
  #1 total  exceptions.py:14
> #0 price_of  exceptions.py:7
(debugger) up
#1 exceptions.py:14 total
>   14             result += price_of(name)
(debugger) print
names = ['apple', 'bananna', 'banana']
result = 1000
name = 'bananna'
```

### 2.3 멈출 곳 정하기

| 명령 | 동작 |
|---|---|
| `break` | 설정된 중단점, 감시점, 예외 감시 목록 |
| `break 14` | 현재 파일의 14번 줄 |
| `break helper.py:14` | 현재 파일과 같은 폴더를 기준으로 한 다른 파일의 줄 |
| `break fact` / `break Shop.total` | 함수나 메서드에 들어갈 때 |
| `watch 식` | 식의 값이 바뀌면 멈춘다. 변수가 아직 없으면 `<미정의>`로 취급한다 |
| `delete 대상` | `break`, `watch`에 썼던 줄, 함수, 식을 지운다 |

실행되는 코드가 없는 줄(빈 줄, 주석)에는 중단점을 걸 수 없고, 다음 실행 줄을 알려준다.

```
(debugger) watch quote
감시 시작: quote = <미정의>
(debugger) continue
* watch quote: <미정의> → False  (6번 줄 실행 후)
```

## 3. 추가 기능

### 3.1 `history [변수] [all]` - 이 변수를 누가 바꿨나

`watch`는 앞으로 바뀔 때 멈추지만, 이미 바뀐 뒤라면 처음부터 다시 실행해야 한다.
`history`는 실행 중의 변화를 계속 기록해 두었다가 지나간 변화를 보여준다.

| 사용법 | 동작 |
|---|---|
| `history` | 기록된 변수 이름과 변화 횟수 목록 |
| `history quote` | 지금 보고 있는 함수 호출에서 `quote`가 바뀐 기록 |
| `history quote all` | 모든 함수 호출의 `quote` 기록 |

- 한 기록에는 줄 번호, 함수, 이전 값, 새 값, 그 줄의 소스가 들어간다.
- 줄 번호는 변화를 발견한 줄이 아니라 **값을 바꾼 줄**이다.
- 재귀에서는 호출마다 다른 변수이므로 `fact#1`, `fact#2`처럼 호출 번호를 붙인다.
- `assign`으로 바꾼 값은 `(assign)`으로 표시한다.
- 변수마다 최근 1000개까지 보관하고, 버린 기록이 있으면 알려준다.
- 함수, 클래스, 모듈은 기록하지 않는다.
- 기록 비용이 크므로 `--no-history` 옵션으로 끌 수 있다.

```
(debugger) break 19
중단점 설정: 19
(debugger) continue
* 중단점 19번 줄
[line] markup.py:19 remove_html_markup
>   19     return out
(debugger) history quote
markup.py:6 remove_html_markup#1  <미정의> → False    | quote = False
markup.py:15 remove_html_markup#1  False → True    | quote = not quote
markup.py:15 remove_html_markup#1  True → False    | quote = not quote
```

### 3.2 `catch [예외]` - 예외가 발생한 순간 멈추기

| 사용법 | 동작 |
|---|---|
| `catch` | 모든 예외에서 멈춘다 |
| `catch KeyError` | `KeyError`와 그 하위 클래스에서 멈춘다 |
| `delete catch` | 모든 예외 감시를 지운다 |
| `delete catch KeyError` | 해당 예외 감시만 지운다 |

- `try/except`로 처리되는 예외에서도 멈춘다. 조용히 삼켜진 예외를 찾기 위해서다.
- 예외가 호출자로 전파되어도 같은 예외에는 한 번만 멈춘다.
- `StopIteration`, `StopAsyncIteration`, `GeneratorExit`는 반복문의 정상 동작이므로 이름을 직접 지정했을 때만 멈춘다.

```
(debugger) catch
예외 감시: 전체
(debugger) continue
* catch KeyError
[exception] exceptions.py:7 price_of
>    7     return PRICES[name]
  예외: KeyError: 'bananna'
```

### 3.3 `break 위치 if 조건` - 조건부 중단점

`break 14 if c == '"'`, `break fact if n == 0`

- 그 위치에 도달했을 때 조건이 참이면 멈춘다.
- 조건을 계산하다 오류가 나면 조용히 지나치지 않고, 오류를 알리며 멈춘다.
- 같은 위치에 다시 `break`를 쓰면 조건이 바뀐다.

```
(debugger) break fact if n == 0
중단점 설정: fact if n == 0
(debugger) continue
* 중단점 함수 fact (조건: n == 0)
[call] recursion.py:4 fact
>    4 def fact(n):
```

## 4. 따라 하기: 사라진 따옴표 찾기

`examples/markup.py`는 HTML 태그를 지우는 함수다. `<b>"foo"</b>`를 넣으면 `"foo"`가 나와야 하는데 `foo`가 나온다.

1. `python debugger.py examples/markup.py`
2. `break 19`, `continue`로 함수 끝까지 간다.
3. `history quote`를 보면 15번 줄이 `quote`를 `True`로 바꿨다. 이 입력의 따옴표는 태그 밖에 있으므로 바뀌면 안 된다.
4. `quit` 후 다시 실행해 `break 14 if c == '"'`, `continue`로 그 순간에 멈춘다.
5. 조건을 직접 계산한다.

```
(debugger) print tag
tag = False
(debugger) print c == '"' or c == "'" and tag
c == '"' or c == "'" and tag = True
(debugger) print (c == '"' or c == "'") and tag
(c == '"' or c == "'") and tag = False
```

`and`가 `or`보다 먼저 묶이는 것이 원인이다. 14번 줄에 괄호를 넣으면 `"foo"`가 출력된다.

## 5. 한계

- `threading`으로 만든 다른 스레드는 추적하지 않는다.
- 표준 라이브러리와 설치된 패키지 안에서는 멈추지 않는다. 거기서 호출한 내 코드에서는 멈춘다.
- 매 줄마다 디버거 코드가 실행되므로 느리다. `history`가 켜져 있으면 더 느리다.
- 값의 변화는 `repr()` 문자열로 비교한다. `repr`에 드러나지 않는 변화는 `watch`와 `history`가 알아채지 못한다. `repr`을 직접 정의하지 않은 객체는 속성까지 비교한다.
- `print`, `watch`, 조건식은 실제로 실행된다. `items.pop()`처럼 상태를 바꾸는 식을 쓰면 프로그램도 바뀐다.
- `quit`은 대상 프로그램에 예외를 일으켜 끝내므로 `finally` 블록은 실행된다.

## 6. 테스트

```
python -m unittest discover -s tests
```
