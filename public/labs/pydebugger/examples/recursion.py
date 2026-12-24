"""재귀와 호출 스택 연습용."""


def fact(n):
    if n == 0:
        return 1
    rest = fact(n - 1)
    return n * rest


def main():
    result = fact(3)
    print(result)


main()
