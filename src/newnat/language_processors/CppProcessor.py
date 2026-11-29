from newnat.language_processors.CStyleProcessor import CStyleProcessor, CStyleParterns


class CppParterns(CStyleParterns):
    INT_DECL = "int"
    FALSE = "false"
    TRUE = "true"


class CppProcessor(CStyleProcessor):
    language = "cpp"
    parterns = CppParterns

    _KNOWN = {"NULL", "EOF", "stdin", "stdout", "stderr", "errno", "main", "nullptr"}

    def is_protected_name(self, name: str) -> bool:
        return name in self._KNOWN or name.isupper() or name.startswith("__")
