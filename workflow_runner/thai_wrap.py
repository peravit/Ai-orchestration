"""Use the Windows ICU dictionary for optional Word line-break hints."""
import ctypes as c
import os
import re
from functools import lru_cache


@lru_cache(maxsize=1)
def library():
    if os.name=="nt":
        try:
            icu=c.CDLL("icu.dll",winmode=0x800)  # System32
            icu.ubrk_open.restype=c.c_void_p
            icu.ubrk_open.argtypes=[c.c_int,c.c_char_p,c.c_wchar_p,c.c_int32,c.POINTER(c.c_int32)]
            icu.ubrk_next.argtypes=[c.c_void_p]
            icu.ubrk_close.argtypes=[c.c_void_p]
            icu.ubrk_close.restype=None
            return icu
        except (AttributeError,OSError):
            return None


def hints(text):
    icu=library()
    if not icu:
        return text

    def split(match):
        # Only Thai text is passed. Its indices are also UTF-16 code unit offsets.
        word=match[0]
        status=c.c_int32()
        buf=c.create_unicode_buffer(word)
        it=icu.ubrk_open(1,b"th",buf,len(word),c.byref(status))
        if not it:
            return word
        try:
            if status.value>0:
                return word
            offsets=[0]
            while (n:=icu.ubrk_next(it))!=-1:
                offsets.append(n)
            if offsets[-1]!=len(word):
                return word
            return "\u200b".join(word[i:j] for i,j in zip(offsets,offsets[1:]))
        finally:
            icu.ubrk_close(it)
    return re.sub(r"[ก-๎]{10,}",split,text)
