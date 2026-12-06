"""流式回答的“引用行”缓冲：保证模型输出的“引用:[编号]”行不会出现在任何增量里。"""

from app.prompts import CITATION_LINE

# 以它开头（或是它的前缀）的末行可能是引用行，先扣下，等整行到齐再判断
_CITATION_WORD = "引用"


class CitationHold:
    """逐段喂入模型输出，返回现在可以安全发给前端的新增文字。

    规则：
    - 末尾的空白一律扣下，等后面有了文字再一起发出；
    - 还没结束的末行如果是“引用”的前缀或以“引用”开头，整行扣下，行结束后再判断；
    - 一旦出现整行符合引用行格式的行，从该行起（包括它后面的任何内容）不再发出任何增量，
      最终回答以 done 事件为准。
    发出的文字永远是完整输出的一个前缀，所以前端把增量连起来不会出现重复或错位。
    """

    def __init__(self) -> None:
        self._text = ""
        self._sent = 0
        self.blocked = False

    def feed(self, piece: str) -> str:
        if self.blocked:
            return ""
        self._text += piece
        text = self._text
        end, start = len(text), 0
        while (newline := text.find("\n", start)) >= 0:
            if CITATION_LINE.fullmatch(text[start:newline].strip()):
                self.blocked = True
                end = start
                break
            start = newline + 1
        else:
            tail = text[start:].lstrip()
            if not tail or _CITATION_WORD.startswith(tail) or tail.startswith(_CITATION_WORD):
                end = start
        safe = text[:end].rstrip()
        fresh = safe[self._sent :]
        self._sent = max(self._sent, len(safe))
        return fresh
