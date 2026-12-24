#!/usr/bin/env python3
"""debugger.py - sys.settrace로 만든 작은 파이썬 디버거

사용법:
    python debugger.py [--no-history] 대상.py [대상의 인자...]

코드 안에서 쓸 때:
    from debugger import Debugger
    with Debugger():
        my_function()

The Debugging Book의 "How Debuggers Work"를 바탕으로 만들었다.
https://www.debuggingbook.org/html/Debugger.html
"""

import dis
import functools
import linecache
import os
import sys
import sysconfig
import traceback
import types
from collections import deque, namedtuple

if sys.version_info < (3, 13):
    sys.exit("Python 3.13 이상이 필요합니다. (assign이 PEP 667의 f_locals에 의존)")

THIS_FILE = sys._getframe().f_code.co_filename
LIBRARY_DIRS = tuple({
    os.path.join(os.path.realpath(sysconfig.get_path(name)), "")
    for name in ("stdlib", "platstdlib", "purelib", "platlib")
})

ALIASES = {
    "s": "step", "n": "next", "c": "continue", "f": "finish",
    "b": "break", "p": "print", "l": "list", "w": "where",
    "u": "up", "d": "down", "h": "help", "q": "quit",
}


class _Undefined:
    """변수가 아직 없음을 나타낸다. None은 진짜 값일 수 있어서 쓸 수 없다."""

    def __repr__(self):
        return "<미정의>"


UNDEFINED = _Undefined()

HISTORY_LIMIT = 1000
# 값의 변화가 아니라 정의에 해당하는 것들은 history에 남기지 않는다.
NOT_RECORDED = (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType)
# 반복문이 끝날 때 정상적으로 발생하는 예외. 이름을 직접 지정해야 멈춘다.
CONTROL_FLOW = (StopIteration, StopAsyncIteration, GeneratorExit)

# scope에 프레임을 넣으면 끝난 함수의 변수가 해제되지 않으므로 번호를 쓴다.
Change = namedtuple("Change", "scope call path line old new")


class DebuggerQuit(BaseException):
    """quit 명령. 대상의 `except Exception`에 잡히지 않도록 BaseException을 상속한다."""


def snapshot(value):
    """값의 현재 모습을 문자열로 찍는다.

    객체를 그대로 저장하면 리스트처럼 바뀔 수 있는 값은 나중에 함께 바뀌어
    "이전 값"을 알 수 없으므로 문자열로 남긴다.
    """
    try:
        if type(value).__repr__ is object.__repr__ and hasattr(value, "__dict__"):
            return f"<{type(value).__name__} {vars(value)!r}>"
        return repr(value)
    except Exception as err:
        return f"<repr 실패: {type(err).__name__}>"


# 매 줄마다 불리므로 파일별 결과를 기억해 둔다.
real_path = functools.cache(os.path.realpath)


@functools.cache
def is_user_file(filename):
    if filename == THIS_FILE or filename.startswith("<"):
        return False
    return not real_path(filename).startswith(LIBRARY_DIRS)


def shorten(text, limit=200):
    return text if len(text) <= limit else text[:limit] + f"... ({len(text)}자)"


def leave_kind(frame):
    """return 이벤트가 온 이유: 'return', 'yield', 'unwind'(예외로 빠져나감)

    settrace는 세 경우 모두 'return'을 보내므로 마지막으로 실행한 명령어로 구분한다.
    """
    name = dis.opname[frame.f_code.co_code[frame.f_lasti]]
    if name.startswith("RETURN_"):
        return "return"
    if name == "YIELD_VALUE":
        return "yield"
    return "unwind"


def code_lines(code):
    """코드 객체와 그 안의 함수들에서 실제로 실행되는 줄 번호 집합"""
    lines = {line for _, _, line in code.co_lines() if line}
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            lines |= code_lines(const)
    return lines


class Debugger:
    """대화형 디버거"""

    def __init__(self, *, file=None, input_fn=None, history=True):
        self.file = file
        self.input_fn = input_fn or input

        # 지금 멈춘 곳
        self.frame = None       # 실행 중인 프레임
        self.event = None
        self.arg = None
        self.stack = []         # 안쪽(현재)에서 바깥쪽 순서의 프레임
        self.view = 0           # up/down으로 보고 있는 stack 위치

        # 언제 다시 멈출까
        self.mode = "step"      # step, continue, next, until, finish
        self.target_frame = None
        self.target_line = 0
        self.outer_frames = []

        self.breakpoints = {}       # (파일, 줄) -> 조건 또는 None
        self.function_breaks = {}   # 함수 이름 -> 조건 또는 None
        self.watches = {}           # 식 -> {범위: 이전 값}

        self.catches = set()        # 예외 이름. "*"는 모든 예외
        self.caught = None          # 마지막으로 멈춘 예외 (전파될 때 중복 방지)

        self.record_history = history
        self.history = {}       # 변수 이름 -> 최근 Change들
        self.change_count = {}  # 변수 이름 -> 버린 것까지 포함한 전체 횟수
        self.known = {}         # 범위(프레임 또는 모듈) -> {변수: 마지막 값}
        self.call_count = {}    # 코드 객체 -> 호출 횟수
        self.call_label = {}    # 프레임 -> (고유 번호, "fact#2")
        self.total_calls = 0

        self.last_line = {}     # 프레임 -> 그 프레임에서 마지막으로 실행한 줄
        self.interact = False
        self.last_command = ""

    # ---- 추적 켜고 끄기 -------------------------------------------------

    def __enter__(self):
        self.original_trace = sys.gettrace()
        # settrace는 앞으로 호출될 함수에만 적용된다.
        # with 블록이 있는 프레임은 이미 실행 중이므로 직접 등록한다.
        self.with_frame = sys._getframe(1)
        if self.is_user_code(self.with_frame):
            self.with_frame.f_trace = self._traceit
        sys.settrace(self._traceit)
        return self

    def __exit__(self, exc_type, exc_value, tb):
        sys.settrace(self.original_trace)
        self.with_frame.f_trace = None
        self.forget_frames()
        return exc_type is DebuggerQuit     # quit만 조용히 끝낸다

    def forget_frames(self):
        """프레임을 붙잡고 있으면 그 안의 변수도 해제되지 않으므로 놓아준다."""
        self.frame = self.target_frame = self.with_frame = None
        self.stack, self.outer_frames = [], []
        self.caught = None
        self.last_line.clear()
        self.known.clear()
        self.call_label.clear()
        for values in self.watches.values():
            values.clear()

    def run_file(self, path, args=()):
        """파이썬 파일을 __main__으로 실행하며 디버깅한다. 종료 코드를 돌려준다."""
        path = os.path.abspath(path)
        with open(path, "rb") as f:
            source = f.read()
        try:
            code = compile(source, path, "exec", dont_inherit=True)
        except SyntaxError:
            traceback.print_exc(limit=0)
            return 1

        module = types.ModuleType("__main__")
        module.__file__ = path
        saved = sys.argv, sys.path[:], sys.modules["__main__"]
        sys.argv = [path, *args]
        sys.path[0] = os.path.dirname(path)
        sys.modules["__main__"] = module
        try:
            sys.settrace(self._traceit)
            try:
                exec(code, module.__dict__)
            finally:
                sys.settrace(None)
        except DebuggerQuit:
            self.log("디버깅을 끝냅니다.")
            return 0
        except SystemExit as err:
            if err.code is None or isinstance(err.code, int):
                return err.code or 0
            print(err.code, file=sys.stderr)
            return 1
        except BaseException as err:
            tb = err.__traceback__
            while tb and tb.tb_frame.f_code.co_filename == THIS_FILE:
                tb = tb.tb_next
            traceback.print_exception(type(err), err, tb)
            return 1
        finally:
            sys.argv, sys.path[:], sys.modules["__main__"] = saved
            self.with_frame = None
            self.forget_frames()
        self.log("프로그램이 끝났습니다.")
        return 0

    # ---- 추적 함수 ------------------------------------------------------

    def is_user_code(self, frame):
        return is_user_file(frame.f_code.co_filename)

    def _traceit(self, frame, event, arg):
        """파이썬이 이벤트마다 부르는 함수. 자신을 반환해야 line 이벤트가 이어진다."""
        if not self.is_user_code(frame):
            return None
        self.traceit(frame, event, arg)
        return self._traceit

    def traceit(self, frame, event, arg):
        self.frame, self.event, self.arg = frame, event, arg
        # 제너레이터는 재개될 때도 call이 오므로 처음 보는 프레임인지 따로 확인한다.
        is_new = frame not in self.last_line
        previous_line = self.last_line.get(frame, frame.f_lineno)

        if self.record_history:
            self.record_changes(frame, is_new, previous_line)
        reasons = self.stop_here(is_new, previous_line)

        if event == "return" and leave_kind(frame) != "yield":
            self.last_line.pop(frame, None)
        else:
            # line은 실행 직전에 온다. 다음 이벤트에서 이 줄이 "방금 실행한 줄"이 된다.
            self.last_line[frame] = frame.f_lineno

        if reasons is not None:
            self.interaction_loop(reasons)

        if event == "return" and leave_kind(frame) != "yield":
            for values in self.watches.values():
                values.pop(frame, None)
            self.known.pop(frame, None)
            self.call_label.pop(frame, None)

    # ---- 변수 변화 기록 --------------------------------------------------

    def record_changes(self, frame, is_new, line, assigned=False):
        """마지막으로 본 값과 비교해 달라진 변수를 history에 추가한다."""
        code = frame.f_code
        if is_new:
            number = self.call_count[code] = self.call_count.get(code, 0) + 1
            name = code.co_qualname
            self.total_calls += 1
            label = name if name == "<module>" else f"{name}#{number}"
            self.call_label[frame] = self.total_calls, label

        if frame.f_locals is frame.f_globals:       # 모듈의 최상위 코드
            self.compare(frame, id(frame.f_globals), dict(frame.f_globals), line, assigned)
            return
        self.compare(frame, frame, dict(frame.f_locals), line, assigned)
        # 함수 안에서는 코드에 이름이 나오는 전역 변수만 비교해 비용을 줄인다.
        used = {name: frame.f_globals.get(name, UNDEFINED) for name in code.co_names}
        self.compare(frame, id(frame.f_globals), used, line, assigned, partial=True)

    def compare(self, frame, scope, values, line, assigned, partial=False):
        first_time = scope not in self.known
        known = self.known.setdefault(scope, {})
        if not partial:
            for name in known.keys() - values.keys():       # del로 사라진 변수
                values[name] = UNDEFINED
        for name, value in values.items():
            if name.startswith("__") or isinstance(value, NOT_RECORDED):
                continue
            new = snapshot(value)
            old = known.get(name, repr(UNDEFINED))
            if new == old:
                continue
            known[name] = new
            if partial and first_time:
                continue        # 다른 모듈의 전역을 처음 본 것뿐, 바뀐 것이 아니다
            changes = self.history.setdefault(name, deque(maxlen=HISTORY_LIMIT))
            number, label = self.call_label[frame]
            changes.append(Change(
                scope=number if scope is frame else ("global", scope),
                call=label,
                path=frame.f_code.co_filename,
                line=None if assigned else line,
                old=old,
                new=new,
            ))
            self.change_count[name] = self.change_count.get(name, 0) + 1

    # ---- 멈출지 판단 ----------------------------------------------------

    def stop_here(self, is_new, previous_line):
        """멈춰야 하면 이유 목록(빈 목록도 가능), 아니면 None"""
        reasons = []
        # 아래 확인들은 상태를 갱신하므로 이미 멈추기로 했어도 모두 실행한다.
        reasons += self.check_watches(is_new, previous_line)
        reasons += self.check_breakpoints(is_new)
        reasons += self.check_catches()
        if reasons or self.mode_says_stop():
            return reasons
        return None

    def mode_says_stop(self):
        frame, event = self.frame, self.event
        if event == "call" and frame.f_code.co_name == "<module>":
            return False            # 파일의 시작. 0번 줄이라 보여줄 것이 없다.
        if self.mode == "step":
            return True
        if self.mode == "continue":
            return False
        if self.mode == "finish":
            return (frame is self.target_frame and event == "return"
                    and leave_kind(frame) != "yield")
        # next와 until: 바깥 프레임으로 돌아왔다면 함수가 끝난 것이다.
        if any(frame is outer for outer in self.outer_frames):
            return True
        if frame is not self.target_frame:
            return False            # 더 깊은 호출 안쪽. 재귀여도 프레임은 다르다.
        if self.mode == "until" and event == "line":
            return frame.f_lineno > self.target_line
        return self.mode == "next" or event == "return"

    def check_breakpoints(self, is_new):
        frame, code = self.frame, self.frame.f_code
        entering = self.event == "call" and is_new
        if not (entering or self.event == "line"):
            return []

        found = []
        key = (real_path(code.co_filename), frame.f_lineno)
        if key in self.breakpoints:
            found.append((f"중단점 {frame.f_lineno}번 줄", self.breakpoints[key]))
        if entering:
            for name in {code.co_name, code.co_qualname}:
                if name in self.function_breaks:
                    found.append((f"중단점 함수 {name}", self.function_breaks[name]))

        reasons = []
        for label, condition in found:
            if condition is None:
                reasons.append(label)
                continue
            try:
                if self.evaluate(condition, frame):
                    reasons.append(f"{label} (조건: {condition})")
            except Exception as err:
                reasons.append(f"{label} - 조건 오류 {type(err).__name__}: {err}")
        return reasons

    def check_catches(self):
        if self.event != "exception" or not self.catches:
            return []
        exc_type, exc_value, _ = self.arg
        if exc_value is self.caught:
            return []           # 호출자로 전파되며 다시 온 같은 예외
        names = {cls.__name__ for cls in exc_type.__mro__}
        if not (names & self.catches
                or "*" in self.catches and not issubclass(exc_type, CONTROL_FLOW)):
            return []
        self.caught = exc_value
        return [f"catch {exc_type.__name__}"]

    def watch_scope(self, expr, frame):
        """감시 식의 이전 값을 어디에 저장할지 정한다.

        지역 변수가 들어 있으면 호출마다 다른 변수이므로 프레임별로,
        전역 변수만 있으면 모듈에 하나로 저장한다.
        """
        code = frame.f_code
        local_names = {*code.co_varnames, *code.co_cellvars, *code.co_freevars}
        used = compile(expr, "<watch>", "eval").co_names
        return frame if local_names & set(used) else id(frame.f_globals)

    def watch_value(self, expr, frame):
        try:
            return snapshot(self.evaluate(expr, frame))
        except Exception:
            return repr(UNDEFINED)

    def check_watches(self, is_new, previous_line):
        reasons = []
        for expr, values in self.watches.items():
            scope = self.watch_scope(expr, self.frame)
            new = self.watch_value(expr, self.frame)
            old = values.get(scope)
            values[scope] = new
            if old is not None and old != new:
                reasons.append(f"watch {expr}: {shorten(old)} → {shorten(new)}"
                               f"  ({previous_line}번 줄 실행 후)")
        return reasons

    # ---- 대화 ----------------------------------------------------------

    def log(self, *objects):
        print(*objects, file=self.file or sys.stdout, flush=True)

    def interaction_loop(self, reasons):
        self.stack = []
        frame = self.frame
        while frame is not None:
            filename = frame.f_code.co_filename
            if filename == THIS_FILE:
                break               # run_file의 exec. 그 바깥은 디버거의 스택이다.
            if not filename.startswith("<frozen"):
                self.stack.append(frame)
            frame = frame.f_back
        self.view = 0

        for reason in reasons:
            self.log("*", reason)
        self.print_status()

        self.interact = True
        while self.interact:
            try:
                command = self.input_fn("(debugger) ")
            except EOFError:
                self.log()
                command = "quit"
            except KeyboardInterrupt:
                self.log()
                continue
            self.execute(command)

    def print_status(self):
        frame, code = self.frame, self.frame.f_code
        self.log(f"[{self.event}] {os.path.basename(code.co_filename)}:"
                 f"{frame.f_lineno} {code.co_qualname}")
        self.print_source_line(frame)
        if self.event == "return":
            kind = leave_kind(frame)
            if kind == "unwind":
                self.log("  예외 때문에 함수를 빠져나갑니다.")
            else:
                word = "반환값" if kind == "return" else "yield 값"
                self.log(f"  {word}: {shorten(snapshot(self.arg))}")
        elif self.event == "exception":
            exc_type, exc_value, _ = self.arg
            self.log(f"  예외: {exc_type.__name__}: {exc_value}")

    def print_source_line(self, frame):
        text = linecache.getline(frame.f_code.co_filename, frame.f_lineno, frame.f_globals)
        self.log(f"> {frame.f_lineno:4} {text.rstrip()}")

    def commands(self):
        return sorted(name.removesuffix("_command") for name in dir(self)
                      if name.endswith("_command") and callable(getattr(self, name)))

    def lookup(self, name):
        """정확한 이름, 별명, 하나로 정해지는 앞글자 순서로 찾는다."""
        names = self.commands()
        name = ALIASES.get(name, name)
        if name in names:
            return name
        matches = [n for n in names if n.startswith(name)]
        if len(matches) == 1:
            return matches[0]
        if matches:
            self.log(f"'{name}'에 해당하는 명령어가 여러 개입니다:", ", ".join(matches))
        else:
            self.log(f"모르는 명령어 '{name}'. help를 입력해 보세요.")
        return None

    def execute(self, line):
        line = line.strip() or self.last_command    # 빈 입력은 직전 명령 반복
        if not line:
            return
        self.last_command = line
        name, _, arg = line.partition(" ")
        found = self.lookup(name)
        if found:
            getattr(self, found + "_command")(arg.strip())

    @property
    def viewed_frame(self):
        return self.stack[self.view]

    def evaluate(self, expr, frame):
        # 지역 변수를 전역에 합쳐 넘긴다. 따로 넘기면 식 안의
        # 제너레이터 식(any(x > n for x in xs))이 지역 변수를 찾지 못한다.
        return eval(expr, {**frame.f_globals, **frame.f_locals})

    def usage(self, command):
        self.log("사용법:", getattr(self, command + "_command").__doc__)

    # ---- 실행 제어 명령 ---------------------------------------------------

    def resume(self, mode, frame=None, line=0):
        self.mode = mode
        self.target_frame = frame
        self.target_line = line
        self.outer_frames = []
        if mode in ("next", "until"):
            outer = frame.f_back
            while outer is not None:
                self.outer_frames.append(outer)
                outer = outer.f_back
        self.interact = False

    def step_command(self, arg=""):
        """step - 다음 이벤트까지 실행한다. 함수 호출이면 안으로 들어간다."""
        self.resume("step")

    def next_command(self, arg=""):
        """next - 현재 함수의 다음 줄까지 실행한다. 호출된 함수는 통째로 실행한다."""
        if self.event == "return":
            self.resume("step")     # 이 함수는 끝났으므로 호출자에서 멈춘다
        else:
            self.resume("next", self.frame)

    def until_command(self, arg=""):
        """until [줄] - 지정한 줄(생략하면 현재 줄)보다 큰 줄에 도달할 때까지 실행한다."""
        try:
            line = int(arg) if arg else self.frame.f_lineno
        except ValueError:
            return self.usage("until")
        if self.event == "return":
            self.resume("step")
        else:
            self.resume("until", self.frame, line)

    def finish_command(self, arg=""):
        """finish - 현재 함수가 반환할 때까지 실행한다."""
        if self.event == "return" and leave_kind(self.frame) != "yield":
            self.resume("step")
        else:
            self.resume("finish", self.frame)

    def continue_command(self, arg=""):
        """continue - 다음 중단점이나 감시점까지 실행한다."""
        self.resume("continue")

    def quit_command(self, arg=""):
        """quit - 대상 프로그램을 중단하고 디버깅을 끝낸다."""
        raise DebuggerQuit

    # ---- 상태를 보는 명령 --------------------------------------------------

    def print_command(self, arg=""):
        """print [식] - 식의 값을 출력한다. 생략하면 모든 지역 변수를 출력한다."""
        frame = self.viewed_frame
        if arg:
            try:
                self.log(f"{arg} = {snapshot(self.evaluate(arg, frame))}")
            except Exception as err:
                self.log(f"{type(err).__name__}: {err}")
            return
        for name, value in dict(frame.f_locals).items():
            if not name.startswith("__"):
                self.log(f"{name} = {shorten(snapshot(value))}")

    def assign_command(self, arg=""):
        """assign 변수=식 - 변수에 새 값을 넣는다."""
        name, sep, expr = arg.partition("=")
        name = name.strip()
        if not sep or not name.isidentifier():
            return self.usage("assign")
        frame, code = self.viewed_frame, self.viewed_frame.f_code
        try:
            value = self.evaluate(expr.strip(), frame)
        except Exception as err:
            return self.log(f"{type(err).__name__}: {err}")

        is_function = code.co_flags & 0x02      # CO_NEWLOCALS
        if not is_function or name in (code.co_varnames + code.co_cellvars + code.co_freevars):
            frame.f_locals[name] = value
        elif name in frame.f_globals:
            frame.f_globals[name] = value
        else:
            return self.log(f"'{name}' 변수가 이 함수에 없습니다.")
        self.log(f"{name} = {snapshot(value)}")
        self.after_assign(frame, name)

    def after_assign(self, frame, name):
        if self.record_history and frame in self.call_label:
            self.record_changes(frame, False, None, assigned=True)
        for expr, values in self.watches.items():   # 내가 바꾼 값에는 멈추지 않는다
            values[self.watch_scope(expr, frame)] = self.watch_value(expr, frame)

    def list_command(self, arg=""):
        """list [함수] - 현재 함수(최상위 코드면 앞뒤 5줄)나 지정한 함수의 소스를 보여준다."""
        frame = self.viewed_frame
        code, current = frame.f_code, frame.f_lineno
        if arg:
            try:
                code = self.evaluate(arg, frame).__code__
            except Exception as err:
                return self.log(f"소스를 찾을 수 없습니다. {type(err).__name__}: {err}")
        path = code.co_filename
        source = linecache.getlines(path, frame.f_globals)
        if code.co_name == "<module>":
            first, last = max(1, current - 5), min(len(source), current + 5)
        else:
            first, last = code.co_firstlineno, max(code_lines(code))
        for number in range(first, last + 1):
            here = ">" if code is frame.f_code and number == current else " "
            stop = "#" if (real_path(path), number) in self.breakpoints else " "
            text = source[number - 1].rstrip() if number <= len(source) else ""
            self.log(f"{here}{stop}{number:4} {text}")

    def where_command(self, arg=""):
        """where - 호출 스택을 출력한다. >가 지금 보고 있는 프레임이다."""
        for index in reversed(range(len(self.stack))):
            frame = self.stack[index]
            mark = ">" if index == self.view else " "
            self.log(f"{mark} #{index} {frame.f_code.co_qualname}  "
                     f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno}")

    def move_view(self, distance):
        target = self.view + distance
        if not 0 <= target < len(self.stack):
            return self.log("더 이동할 프레임이 없습니다.")
        self.view = target
        frame = self.viewed_frame
        self.log(f"#{target} {os.path.basename(frame.f_code.co_filename)}:"
                 f"{frame.f_lineno} {frame.f_code.co_qualname}")
        self.print_source_line(frame)

    def up_command(self, arg=""):
        """up - 나를 호출한 함수로 시점을 옮긴다. 실행 위치는 그대로다."""
        self.move_view(+1)

    def down_command(self, arg=""):
        """down - up으로 올라간 시점을 한 칸 되돌린다."""
        self.move_view(-1)

    # ---- 멈출 곳을 정하는 명령 ----------------------------------------------

    def parse_location(self, text):
        """'12' 또는 '파일.py:12'를 (파일, 줄)로 바꾼다. 줄 번호가 아니면 None."""
        path, sep, number = text.rpartition(":")
        if not number.isdigit():
            return None
        current = self.viewed_frame.f_code.co_filename
        if sep:
            path = os.path.join(os.path.dirname(current), path)
        else:
            path = current
        return os.path.realpath(path), int(number)

    def check_location(self, key):
        """실행되는 코드가 있는 줄이면 True. 빈 줄의 중단점은 영원히 걸리지 않는다."""
        path, line = key
        try:
            with open(path, "rb") as f:
                lines = code_lines(compile(f.read(), path, "exec", dont_inherit=True))
        except (OSError, SyntaxError, ValueError) as err:
            self.log(f"파일을 읽을 수 없습니다: {err}")
            return False
        if line in lines:
            return True
        after = min((n for n in lines if n > line), default=None)
        self.log(f"{line}번 줄에는 실행되는 코드가 없습니다."
                 + (f" 다음 실행 줄은 {after}번입니다." if after else ""))
        return False

    def break_command(self, arg=""):
        """break [줄 | 파일:줄 | 함수] [if 조건] - 중단점을 설정한다. 생략하면 목록을 보여준다."""
        if not arg:
            return self.list_stops()
        where, has_condition, condition = arg.partition(" if ")
        where, condition = where.strip(), condition.strip() if has_condition else None
        if condition is not None:
            try:
                compile(condition, "<condition>", "eval")
            except SyntaxError as err:
                return self.log(f"조건의 SyntaxError: {err.msg}")
        key = self.parse_location(where)
        if key:
            if not self.check_location(key):
                return
            self.breakpoints[key] = condition
        elif all(part.isidentifier() for part in where.split(".")):
            self.function_breaks[where] = condition
        else:
            return self.usage("break")
        self.log(f"중단점 설정: {arg}")

    def list_stops(self):
        def suffix(condition):
            return f" if {condition}" if condition else ""

        lines = []
        for (path, line), condition in sorted(self.breakpoints.items(), key=lambda i: i[0]):
            lines.append(f"중단점 {os.path.basename(path)}:{line}{suffix(condition)}")
        for name, condition in self.function_breaks.items():
            lines.append(f"중단점 함수 {name}{suffix(condition)}")
        lines += [f"예외 {'전체' if name == '*' else name}" for name in sorted(self.catches)]
        lines += [f"감시점 {expr}" for expr in self.watches]
        self.log("\n".join(lines) or "설정된 중단점이 없습니다.")

    def watch_command(self, arg=""):
        """watch [식] - 식의 값이 바뀌면 멈춘다. 생략하면 목록을 보여준다."""
        if not arg:
            return self.list_stops()
        try:
            compile(arg, "<watch>", "eval")
        except SyntaxError as err:
            return self.log(f"SyntaxError: {err.msg}")
        frame = self.viewed_frame
        value = self.watch_value(arg, frame)
        self.watches[arg] = {self.watch_scope(arg, frame): value}
        self.log(f"감시 시작: {arg} = {shorten(value)}")

    def catch_command(self, arg=""):
        """catch [예외] - 예외가 발생한 순간 멈춘다. 생략하면 모든 예외에서 멈춘다."""
        if arg and not arg.isidentifier():
            return self.usage("catch")
        self.catches.add(arg or "*")
        self.log(f"예외 감시: {arg or '전체'}")

    def history_command(self, arg=""):
        """history [변수] [all] - 변수가 바뀐 기록을 보여준다. all이면 모든 호출의 기록."""
        if not self.record_history:
            return self.log("기록이 꺼져 있습니다. (--no-history)")
        if not arg:
            for name, count in sorted(self.change_count.items()):
                self.log(f"{name}: {count}번")
            return
        name, _, option = arg.partition(" ")
        if option not in ("", "all"):
            return self.usage("history")

        frame = self.viewed_frame
        everything = self.history.get(name, ())
        if option:
            changes = list(everything)
        else:       # 지역 변수가 있으면 같은 이름의 전역 변수는 가려진다
            number, _ = self.call_label.get(frame, (None, None))
            changes = ([c for c in everything if c.scope == number]
                       or [c for c in everything if c.scope == ("global", id(frame.f_globals))])
        if not changes:
            hint = f" 다른 호출의 기록은 'history {name} all'" if everything else ""
            return self.log(f"'{name}'의 기록이 없습니다.{hint}")
        dropped = self.change_count[name] - len(everything)
        if dropped:
            self.log(f"(오래된 기록 {dropped}개는 버렸습니다)")
        for change in changes:
            values = f"{shorten(change.old, 60)} → {shorten(change.new, 60)}"
            if change.line is None:
                self.log(f"(assign) {change.call}  {values}")
                continue
            source = linecache.getline(change.path, change.line).strip()
            self.log(f"{os.path.basename(change.path)}:{change.line} {change.call}  "
                     f"{values}    | {source}")

    def delete_command(self, arg=""):
        """delete 줄 | 파일:줄 | 함수 | 감시식 | catch [예외] - 멈출 곳을 지운다."""
        if not arg:
            return self.usage("delete")
        if arg.split()[0] == "catch":
            name = arg[len("catch"):].strip()
            targets = {name} & self.catches if name else set(self.catches)
            self.catches -= targets
            return self.log(f"삭제: {arg}" if targets else "해당하는 예외 감시가 없습니다.")
        deleted = False
        for table, key in ((self.breakpoints, self.parse_location(arg)),
                           (self.function_breaks, arg), (self.watches, arg)):
            if key in table:
                del table[key]
                deleted = True
        self.log(f"삭제: {arg}" if deleted else f"'{arg}'에 해당하는 중단점이 없습니다.")

    def help_command(self, arg=""):
        """help [명령어] - 도움말을 보여준다."""
        if arg:
            found = self.lookup(arg)
            if found:
                self.usage(found)
            return
        for name in self.commands():
            self.log(" ", getattr(self, name + "_command").__doc__)


def main():
    args = sys.argv[1:]
    history = True
    if args and args[0] == "--no-history":
        history = False
        args = args[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if args else 2
    if not os.path.isfile(args[0]):
        print(f"파일을 찾을 수 없습니다: {args[0]}", file=sys.stderr)
        return 2
    return Debugger(history=history).run_file(args[0], args[1:])


if __name__ == "__main__":
    sys.exit(main())
