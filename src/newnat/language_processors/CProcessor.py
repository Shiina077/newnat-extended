from newnat.language_processors.CStyleProcessor import CStyleProcessor, CStyleParterns


class CParterns(CStyleParterns):
    INT_DECL = "int"      # `for (int i = ...)` needs C99+ (default in gcc/clang today)
    FALSE = "0"


class CProcessor(CStyleProcessor):
    language = "c"
    parterns = CParterns

    _KNOWN_MACROS = {"NULL", "EOF", "stdin", "stdout", "stderr", "errno", "main"}

    def is_protected_name(self, name: str) -> bool:
        # ALL_CAPS names are almost always macros/constants defined outside the function
        return name in self._KNOWN_MACROS or name.isupper() or name.startswith("__")
