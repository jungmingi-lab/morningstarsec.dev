"""책의 예제. 큰따옴표가 사라지는 버그가 있다."""


def remove_html_markup(s):
    tag = False
    quote = False
    out = ""

    for c in s:
        if c == '<' and not quote:
            tag = True
        elif c == '>' and not quote:
            tag = False
        elif c == '"' or c == "'" and tag:
            quote = not quote
        elif not tag:
            out = out + c

    return out


print(remove_html_markup('<b>"foo"</b>'))
