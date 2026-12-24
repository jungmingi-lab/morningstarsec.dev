"""python -m unittest discover -s tests"""
import io
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from debugger import Debugger  # noqa: E402


class DebuggerTest(unittest.TestCase):
    def debug(self, source, *commands, files=None):
        """source를 디버거로 실행하고 디버거 출력을 줄 목록으로 돌려준다."""
        self.out = io.StringIO()
        queue = list(commands)

        def feed(prompt):
            if not queue:
                raise EOFError
            command = queue.pop(0)
            self.out.write(f"$ {command}\n")
            return command

        with tempfile.TemporaryDirectory() as folder:
            for name, text in {"t.py": source, **(files or {})}.items():
                with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                    f.write(textwrap.dedent(text).lstrip("\n"))
            self.code = Debugger(file=self.out, input_fn=feed).run_file(
                os.path.join(folder, "t.py"))
        self.assertEqual(queue, [], "쓰이지 않은 명령: " + self.out.getvalue())
        return self.out.getvalue()

    def stops(self, output):
        return [l.split(" ")[0] + " " + l.split(":")[1].split(" ")[0]
                for l in output.splitlines()
                if l.startswith(("[line]", "[call]", "[return]", "[exception]"))]

    FACT = """
        def fact(n):
            if n == 0:
                return 1
            rest = fact(n - 1)
            return n * rest

        x = fact(3)
        y = x
    """

    def test_step_enters_function(self):
        out = self.debug(self.FACT, "step", "step", "step", "continue")
        self.assertEqual(self.stops(out), ["[line] 1", "[line] 7", "[call] 1", "[line] 2"])

    def test_next_skips_recursion(self):
        out = self.debug(self.FACT, "next", "step", "next", "next", "next",
                         "print rest", "print n", "continue")
        self.assertEqual(self.stops(out),
                         ["[line] 1", "[line] 7", "[call] 1", "[line] 2", "[line] 4", "[line] 5"])
        self.assertIn("rest = 2", out)
        self.assertIn("n = 3", out)

    def test_next_leaves_function(self):
        # 5번 줄에 처음 도달하는 것은 fact(1). next 두 번이면 호출자 fact(2)로 돌아온다.
        out = self.debug(self.FACT, "break 5", "continue", "print n", "next", "delete 5",
                         "next", "print n", "continue")
        self.assertEqual(self.stops(out), ["[line] 1", "[line] 5", "[return] 5", "[line] 5"])
        self.assertLess(out.index("n = 1"), out.index("n = 2"))

    def test_finish_stops_at_same_frame(self):
        out = self.debug(self.FACT, "next", "step", "finish", "continue")
        self.assertIn("반환값: 6", out)

    def test_until_leaves_loop(self):
        out = self.debug("""
            total = 0
            for i in range(50):
                total += i
            done = total
        """, "break 3", "continue", "delete 3", "until", "print total", "continue")
        self.assertEqual(self.stops(out)[-1], "[line] 4")
        self.assertIn("total = 1225", out)

    def test_until_line(self):
        out = self.debug("a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n",
                         "next", "until 3", "continue")
        self.assertEqual(self.stops(out)[-1], "[line] 4")

    def test_where_up_down(self):
        out = self.debug("""
            def inner():
                x = "inner"
                return x
            def outer():
                x = "outer"
                inner()
            outer()
        """, "break 3", "continue", "where", "up", "print x", "assign x='new'", "print x",
             "down", "print x", "down", "up", "up", "up", "continue")
        self.assertIn("> #0 inner", out)
        self.assertIn("x = 'outer'", out)
        self.assertIn("x = 'new'", out)
        self.assertIn("x = 'inner'", out)
        self.assertEqual(out.count("더 이동할 프레임이 없습니다."), 2)

    def test_watch_undefined_and_mutation(self):
        out = self.debug("""
            def f():
                a = 0
                items = [1]
                items.append(2)
                return items
            f()
        """, "break f", "continue", "watch items", "continue", "continue",
             "delete items", "continue")
        self.assertIn("watch items: <미정의> → [1]  (3번 줄 실행 후)", out)
        self.assertIn("watch items: [1] → [1, 2]  (4번 줄 실행 후)", out)

    def test_watch_global_reports_once(self):
        out = self.debug("""
            n = 0
            def bump():
                global n
                n = 1
            bump()
            end = 1
        """, "next", "watch n", "continue", "continue")
        self.assertEqual(out.count("* watch n"), 1)
        self.assertIn("(4번 줄 실행 후)", out)

    def test_assign_changes_program(self):
        out = self.debug("""
            def f():
                x = 1
                return x
            r = f()
            s = r
        """, "break 3", "break 5", "continue", "assign x = 41 + 1", "assign zz = 1",
             "continue", "print r", "continue")
        self.assertIn("r = 42", out)
        self.assertIn("'zz' 변수가 이 함수에 없습니다.", out)

    def test_breakpoint_in_other_file_only(self):
        out = self.debug("import helper\nhelper.go()\nz = 1\n",
                         "break helper.py:2", "continue", "print v", "continue",
                         files={"helper.py": "def go():\n    v = 1\n    return v\n"})
        self.assertEqual(self.stops(out)[1:], ["[line] 2"])
        self.assertIn("helper.py:2 go", out)

    def test_break_on_blank_line(self):
        out = self.debug("a = 1\n\nb = 2\n", "break 2", "break", "continue")
        self.assertIn("다음 실행 줄은 3번", out)
        self.assertIn("설정된 중단점이 없습니다.", out)

    def test_generator_finish_ignores_yield(self):
        out = self.debug("""
            def g():
                yield 1
                yield 2
                return "end"
            list(g())
        """, "break g", "continue", "finish", "continue")
        self.assertIn("반환값: 'end'", out)
        self.assertEqual(out.count("중단점 함수 g"), 1)   # 재개는 새 호출이 아니다

    def test_unwind_is_not_return(self):
        out = self.debug("""
            def f():
                try:
                    raise KeyError("k")
                finally:
                    z = 1
            try:
                f()
            except KeyError:
                pass
        """, "break f", "continue", "finish", "continue")
        self.assertIn("예외 때문에 함수를 빠져나갑니다.", out)
        self.assertNotIn("반환값", out)

    def test_errors_do_not_kill_debugger(self):
        out = self.debug("a = 1\n", "print zzz", "print 1 +", "foo", "until x", "break !",
                         "assign", "delete", "delete 9", "list zzz", "watch 1 +", "st",
                         "help nope", "continue")
        self.assertIn("NameError", out)
        self.assertIn("모르는 명령어 'foo'", out)

    def test_print_generator_expression(self):
        out = self.debug("""
            def f(xs, n):
                return n
            f([1, 5], 3)
        """, "break 2", "continue", "print any(x > n for x in xs)", "continue")
        self.assertIn("= True", out)

    def test_help_lists_only_documented_commands(self):
        manual = open(os.path.join(ROOT, "MANUAL.md"), encoding="utf-8").read()
        names = Debugger().commands()
        self.assertEqual(len(names), 18)
        for name in names:
            self.assertTrue(getattr(Debugger, name + "_command").__doc__.startswith(name))
            self.assertIn(f"`{name}", manual)

    def test_list_marks(self):
        out = self.debug(self.FACT, "break 4", "continue", "list", "delete 4", "continue")
        self.assertIn(">#   4", out)

    # ---- 추가 기능 ----

    def test_history_blames_changing_line(self):
        out = self.debug("""
            def f():
                q = False
                q = not q
                del q
                return 1
            f()
        """, "break 5", "continue", "history q", "history", "continue")
        self.assertIn("t.py:2 f#1  <미정의> → False    | q = False", out)
        self.assertIn("t.py:3 f#1  False → True    | q = not q", out)
        self.assertIn("t.py:4 f#1  True → <미정의>    | del q", out)
        self.assertIn("q: 3번", out)

    def test_history_separates_recursive_calls(self):
        out = self.debug(self.FACT, "break 3", "continue", "history n", "continue")
        self.assertIn("fact#4  <미정의> → 0", out)
        self.assertNotIn("fact#1", out)
        out = self.debug(self.FACT, "break 8", "continue", "history n", "history n all",
                         "continue")
        self.assertIn("다른 호출의 기록은", out)
        self.assertIn("fact#1  <미정의> → 3", out)

    def test_history_of_global_changed_in_function(self):
        out = self.debug("""
            log = []
            def add(x):
                log.append(x)
            add(1)
            add(2)
            end = 1
        """, "break 6", "continue", "history log", "continue")
        self.assertIn("t.py:3 add#1  [] → [1]", out)
        self.assertIn("t.py:3 add#2  [1] → [1, 2]", out)

    def test_history_assign_attribute_and_limit(self):
        out = self.debug("""
            class P: pass
            p = P()
            p.x = 1
            i = 0
            while i < 1500:
                i += 1
            end = 1
        """, "break 7", "continue", "assign i = -5", "history p", "history i", "continue")
        self.assertIn("<P {}> → <P {'x': 1}>", out)
        self.assertIn("(오래된 기록 502개는 버렸습니다)", out)
        self.assertIn("(assign) <module>  1500 → -5", out)

    def test_history_does_not_keep_objects_alive(self):
        out = self.debug("""
            import weakref
            class P: pass
            def f():
                p = P()
                return weakref.ref(p)
            ref = f()
            end = 1
        """, "break 7", "continue", "print ref()", "continue")
        self.assertIn("ref() = None", out)

    def test_history_can_be_disabled(self):
        path = os.path.join(ROOT, "examples", "markup.py")
        run = subprocess.run([sys.executable, os.path.join(ROOT, "debugger.py"),
                              "--no-history", path], input="history\ncontinue\n",
                             capture_output=True, text=True)
        self.assertIn("기록이 꺼져 있습니다", run.stdout)

    CATCH = """
        def f():
            return {}["k"]
        def g():
            return f()
        try:
            g()
        except KeyError:
            pass
        for i in iter([1]):
            pass
        next(iter([]), None)
        int("x")
    """

    def test_catch_once_per_exception(self):
        out = self.debug(self.CATCH, "catch", "continue", "continue", "continue")
        self.assertEqual(self.stops(out), ["[line] 1", "[exception] 2", "[exception] 12"])
        self.assertEqual(self.code, 1)

    def test_catch_by_base_class_and_delete(self):
        out = self.debug(self.CATCH, "catch LookupError", "break", "continue", "continue")
        self.assertEqual(self.stops(out), ["[line] 1", "[exception] 2"])
        out = self.debug(self.CATCH, "catch KeyError", "delete catch KeyError",
                         "delete catch", "continue")
        self.assertIn("해당하는 예외 감시가 없습니다.", out)

    def test_conditional_break(self):
        out = self.debug("""
            for i in range(10):
                x = i
        """, "break 2 if i == 7", "break", "continue", "print i", "continue")
        self.assertIn("중단점 t.py:2 if i == 7", out)
        self.assertIn("i = 7", out)
        out = self.debug(self.FACT, "break fact if n == 0", "continue", "where", "continue")
        self.assertIn("#4 <module>", out)

    def test_condition_error_stops(self):
        out = self.debug("a = 1\nb = 2\n", "break 2 if zz", "break 2 if (", "continue",
                         "continue")
        self.assertIn("조건 오류 NameError", out)
        self.assertIn("조건의 SyntaxError", out)

    def test_quit_and_exit_codes(self):
        self.debug("a = 1\n", "quit")
        self.assertEqual(self.code, 0)
        self.debug("import sys\nsys.exit(3)\n", "continue")
        self.assertEqual(self.code, 3)

    def test_with_block(self):
        out = io.StringIO()
        queue = ["break sample", "continue", "finish", "next", "quit"]

        def sample():
            return 7

        with Debugger(file=out, input_fn=lambda p: queue.pop(0)):
            sample()
            self.fail("quit 이후 실행되면 안 된다")
        self.assertIn("반환값: 7", out.getvalue())
        self.assertIsNone(sys.gettrace())

    def test_command_line(self):
        path = os.path.join(ROOT, "examples", "markup.py")
        run = subprocess.run([sys.executable, os.path.join(ROOT, "debugger.py"), path],
                             input="continue\n", capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("foo", run.stdout)


if __name__ == "__main__":
    unittest.main()
