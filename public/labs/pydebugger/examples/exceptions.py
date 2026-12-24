"""조용히 삼켜지는 예외 찾기 연습용."""

PRICES = {"apple": 1000, "banana": 500}


def price_of(name):
    return PRICES[name]


def total(names):
    result = 0
    for name in names:
        try:
            result += price_of(name)
        except Exception:
            pass            # 오타가 있어도 아무도 모른다
    return result


print(total(["apple", "bananna", "banana"]))
