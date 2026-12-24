---
title: "파이썬 디버거 직접 만들기 — sys.settrace부터 변수 추적까지"
date: "2026-12-24"
category: "개발"
tags: [Python, Debugger, settrace, Debugging, The Debugging Book]
difficulty: "Project"
readTime: "12 min read"
summary: "The Debugging Book을 읽고 표준 라이브러리만으로 파이썬 디버거를 만들었다. 프레임과 호출 스택, sys.settrace의 이벤트, step·next·finish의 차이를 정리하고, 변수를 바꾼 줄을 거꾸로 찾는 history 명령으로 책의 예제 버그를 추적했다."
---

디버거에서 `next`를 누르면 한 줄이 실행되고 프로그램이 다시 멈춘다. 실행 중인 프로그램을 어떻게 멈추고, 그 안의 변수는 어떻게 읽는 걸까. [The Debugging Book](https://www.debuggingbook.org/)의 세 챕터([Introduction to Debugging](https://www.debuggingbook.org/html/Intro_Debugging.html), [Tracing Executions](https://www.debuggingbook.org/html/Tracer.html), [How Debuggers Work](https://www.debuggingbook.org/html/Debugger.html))를 읽고 파이썬 디버거를 직접 만들며 정리했다.

> 프로그램: [debugger.py](/labs/pydebugger/debugger.py) · 예제: [markup.py](/labs/pydebugger/examples/markup.py) · [recursion.py](/labs/pydebugger/examples/recursion.py) · [exceptions.py](/labs/pydebugger/examples/exceptions.py) · [테스트](/labs/pydebugger/tests/test_debugger.py)<br>
> 메뉴얼: [파이썬 디버거 메뉴얼](/writeups/python-debugger-manual/) · [MANUAL.md](/labs/pydebugger/MANUAL.md)<br>
> 환경: Python 3.15 (3.13 이상 필요), 표준 라이브러리만 사용

## 1. 파이썬이 코드를 실행하는 방식

### 코드 객체와 프레임

파이썬은 소스를 바로 실행하지 않고 먼저 **코드 객체**로 컴파일한다. 코드 객체에는 바이트코드와 함수 이름, 파일 이름 같은 정보가 들어 있고, 한 번 만들어지면 변하지 않는다.

함수를 호출하면 **프레임**이 생긴다. 프레임은 호출 한 번의 상태다. 코드 객체가 요리법이라면 프레임은 요리할 때마다 새로 차리는 조리대에 가깝다. `fact(3)`이 자기 자신을 부르며 `fact(0)`까지 내려가면 코드 객체는 하나지만 프레임은 네 개다.

| 속성 | 내용 |
|---|---|
| `f_code` | 실행하는 코드 객체 |
| `f_lineno` | 현재 줄 번호 |
| `f_locals`, `f_globals` | 지역 변수, 전역 변수 |
| `f_back` | 나를 호출한 프레임 |

`f_back`을 계속 따라가면 호출 스택이 된다. 디버거의 `where`는 이 사슬을 출력하고, `up`은 사슬을 한 칸 올라간다.

### sys.settrace

`sys.settrace()`에 함수를 등록하면 파이썬이 실행 중에 그 함수를 불러준다.

```python
import sys

def add(a, b):
    c = a + b
    return c

def tracer(frame, event, arg):
    print(event, frame.f_code.co_name, frame.f_lineno, dict(frame.f_locals), arg)
    return tracer

sys.settrace(tracer)
add(2, 3)
sys.settrace(None)
```

```text
call add 3 {'a': 2, 'b': 3} None
line add 4 {'a': 2, 'b': 3} None
line add 5 {'a': 2, 'b': 3, 'c': 5} None
return add 5 {'a': 2, 'b': 3, 'c': 5} 5
```

이벤트는 `call`, `line`, `return`, `exception` 네 가지를 사용했다. (바이트코드 단위의 `opcode`도 있지만 기본으로 꺼져 있다.) 출력에서 두 가지를 확인할 수 있다.

첫째, **`line`은 그 줄을 실행하기 직전에 온다.** 4번 줄에서는 아직 `c`가 없다. 디버거가 가리키는 줄은 방금 한 일이 아니라 이제 할 일이다.

둘째, 추적 함수는 **자기 자신을 반환한다.** 등록한 함수는 `call`에서 불리고, 이때 반환한 함수가 그 프레임의 나머지 이벤트를 받는다. `None`을 반환하면 그 함수의 `line`은 오지 않는다. 내 코드가 아닌 라이브러리를 건너뛸 때 이 성질을 썼다.

## 2. 디버거의 구조

추적 함수가 반환해야 대상 프로그램이 다음 줄로 넘어간다. 그러니 추적 함수 안에서 `input()`으로 기다리면 대상은 멈춰 있게 된다. 디버거의 핵심은 이것이 전부다.

```text
traceit()            파이썬이 이벤트마다 호출
  └ stop_here()      멈출 때인가?
      └ interaction_loop()    명령 입력을 기다림
          └ execute()         명령에 맞는 메서드 실행
```

### 사용한 파이썬 문법

**`with`와 컨텍스트 매니저.** `with Debugger():`에 들어갈 때 `__enter__`가 추적을 켜고, 나갈 때 `__exit__`가 끈다. 중간에 예외가 나도 `__exit__`는 실행되므로 추적이 켜진 채 남지 않는다.

**`getattr`로 명령 찾기.** `if`를 늘어놓는 대신 이름으로 메서드를 찾는다. `history_command`라는 메서드를 추가하면 `history` 명령이 생기고, `help`는 각 메서드의 docstring을 그대로 보여준다.

```python
getattr(self, found + "_command")(arg.strip())
```

**`eval`과 이름 공간.** `print n + 1`은 멈춘 프레임의 변수로 식을 계산한다. 처음 생각나는 형태는 `eval(식, f_globals, f_locals)`이지만, 이러면 `any(x > n for x in xs)`에서 `n`을 찾지 못한다. 제너레이터 식은 별도의 함수처럼 실행되어 `eval`에 넘긴 지역 변수를 볼 수 없기 때문이다. 두 사전을 합쳐 전역으로 넘겨 해결했다.

```python
eval(expr, {**frame.f_globals, **frame.f_locals})
```

**`compile`과 `exec`.** `python debugger.py 대상.py`로 쓰려면 파일을 읽어 직접 실행해야 한다. `compile`에 실제 경로를 넘겨야 프레임에서 파일 이름을 알 수 있고, `__name__`이 `"__main__"`이어야 `if __name__ == "__main__":` 아래가 실행된다.

## 3. step, next, until, finish는 무엇이 다른가

책의 Exercise 2는 `next`, `where`, `up`/`down`, `until`, `finish`, `watch`와 함수 이름 중단점을 요구한다. 만들고 보니 실행 제어 명령은 모두 같은 일을 했다. 프로그램을 진행시키고, **언제 다시 멈출지**만 다르게 정한다.

| 명령 | 다시 멈추는 조건 |
|---|---|
| `step` | 다음 이벤트 |
| `next` | 같은 프레임의 다음 이벤트, 또는 바깥 프레임으로 돌아왔을 때 |
| `until` | 같은 프레임에서 줄 번호가 기준보다 클 때, 또는 함수가 끝날 때 |
| `finish` | 같은 프레임의 `return` |

여기서 중요한 것은 "같은 함수"가 아니라 **"같은 프레임"** 이다. 재귀 중인 `fact`에서 함수 이름을 비교하면 더 깊은 `fact`에서 멈춘다. 그래서 `frame is self.target_frame`으로 객체 자체를 비교한다.

### return 이벤트가 항상 반환은 아니다

`settrace`는 다음 세 경우에 모두 `return` 이벤트를 보낸다.

- `return`으로 값을 돌려줄 때
- 제너레이터가 `yield`로 잠시 멈출 때
- 예외 때문에 함수를 빠져나갈 때

구분하지 않으면 `finish`가 첫 `yield`에서 멈추고, 예외로 끝난 함수에 "반환값: None"이 표시된다. 프레임이 마지막으로 실행한 바이트코드 명령을 확인해 구분했다.

```python
name = dis.opname[frame.f_code.co_code[frame.f_lasti]]
if name.startswith("RETURN_"):
    return "return"
if name == "YIELD_VALUE":
    return "yield"
return "unwind"
```

### watch와 바뀔 수 있는 값

`watch`는 이전 값과 지금 값을 비교한다. 그런데 이전 값으로 리스트를 그대로 저장하면 변화를 알 수 없다.

```python
items = [1]
old = items
items.append(2)
print(old == items)  # True
```

`old`와 `items`가 같은 리스트이기 때문이다. 그래서 값을 `repr()` 문자열로 저장했다. 아직 만들어지지 않은 변수는 `None`과 구분되도록 별도의 `<미정의>` 값으로 다뤘다.

## 4. 추가한 기능

구현에 들어가기 전에 메뉴얼에 사용법과 동작을 먼저 적었다.

- **`history 변수`**: 변수가 언제, 어느 줄에서 바뀌었는지 보여준다.
- **`catch 예외`**: 예외가 발생한 순간 멈춘다. `except`에서 조용히 사라지는 예외도 잡는다.
- **`break 위치 if 조건`**: 조건이 참일 때만 멈춘다.

가장 만들고 싶었던 것은 `history`다. 디버깅은 드러난 실패에서 원인을 향해 거꾸로 올라가는 일인데, `watch`는 앞으로의 변화만 알려준다. 이미 값이 잘못된 뒤라면 처음부터 다시 실행해야 한다.

구현에서 주의할 점은 줄 번호였다. `line`은 실행 직전에 오므로, 변화를 발견한 시점의 줄은 범인이 아니라 그다음 줄이다. **직전에 실행한 줄**을 기억해 두었다가 기록해야 한다. 함수를 호출하고 돌아오면 줄이 섞이므로 프레임마다 따로 기억한다.

## 5. 직접 만든 디버거로 버그 찾기

책의 예제 `remove_html_markup`은 HTML 태그를 지운다. `<b>"foo"</b>`를 넣으면 `"foo"`가 나와야 하지만 따옴표까지 사라진 `foo`가 나온다. 함수 끝에서 멈추고 `quote`의 기록을 봤다.

```text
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

`quote`는 태그 안의 따옴표를 처리하기 위한 변수다. 이 입력의 따옴표는 태그 밖에 있으니 바뀌면 안 되는데 15번 줄에서 두 번 바뀌었다. 바로 위 14번 줄의 조건을 의심하고, 따옴표를 만나는 순간에 멈춰 직접 계산했다.

```text
(debugger) break 14 if c == '"'
중단점 설정: 14 if c == '"'
(debugger) continue
* 중단점 14번 줄 (조건: c == '"')
[line] markup.py:14 remove_html_markup
>   14         elif c == '"' or c == "'" and tag:
(debugger) print tag
tag = False
(debugger) print c == '"' or c == "'" and tag
c == '"' or c == "'" and tag = True
(debugger) print (c == '"' or c == "'") and tag
(c == '"' or c == "'") and tag = False
```

파이썬에서는 `and`가 `or`보다 먼저 묶인다. 그래서 큰따옴표는 `tag`와 상관없이 조건을 통과했다. 괄호를 넣자 `"foo"`가 출력됐다.

## 6. 만들면서 고친 것들

**책의 설명과 달라진 `f_locals`.** 책은 `frame.f_locals`가 접근할 때마다 다시 채워진다고 설명한다. Python 3.13부터는 [PEP 667](https://peps.python.org/pep-0667/)에 따라 함수의 `f_locals`가 실제 변수와 연결된 프록시다. 값을 넣으면 실제 변수가 바뀌므로 `assign`이 쉬워졌다. 반대로 이전 상태를 남기려면 `dict()`로 복사해야 한다.

**다른 파일의 같은 줄.** 책의 중단점은 줄 번호만 저장해서 다른 파일의 같은 번호 줄에서도 멈춘다. `(파일, 줄)`로 저장했다.

**이미 실행 중인 함수.** `settrace`는 이후에 호출되는 함수에만 적용된다. `with` 블록이 있는 함수는 이미 실행 중이라서 `frame.f_trace`에 직접 등록해야 했다.

**기록이 붙잡은 메모리.** `history`에 프레임을 저장했더니 끝난 함수의 변수까지 해제되지 않는 구조가 됐다. 디버거가 프로그램의 동작을 바꾸면 안 되므로 프레임 대신 호출 번호를 저장했다.

**속도.** 추적 함수는 매 줄마다 불린다. 10만 번 도는 단순 반복문이 시작 시간을 포함해 0.03초에서 3.6초로 늘었다. 줄마다 하던 경로 계산을 파일당 한 번으로 줄이자 0.9초가 됐고, 기록을 끄면 0.27초다. 여전히 느리지만 `settrace`를 쓰는 한 피하기 어려운 비용이다.

**검증.** 명령별 테스트 31개를 작성했다. 또 재귀, 제너레이터, `asyncio`, 스레드가 섞인 프로그램에 무작위 명령을 넣는 세션을 400번 실행해, 디버거를 붙여도 프로그램의 출력이 달라지지 않는지 확인했다.

## 정리

디버거는 특별한 권한으로 프로그램을 들여다보는 도구라고 생각하기 쉽지만, 파이썬에서는 이벤트마다 불리는 함수 하나에서 시작한다. 그 위에 "언제 멈출까"와 "멈춰서 무엇을 볼까"를 하나씩 더하면 익숙한 명령들이 된다.

아직 다른 스레드는 추적하지 못하고, 과거 상태로 돌아가는 기능도 없다. 책의 Exercise 3은 실행 전체를 기록해 뒤로 이동하는 시간여행 디버거를 다룬다. 이미 `history`가 변수의 변화를 기록하고 있으니 다음에 이어서 만들어 볼 만하다.
