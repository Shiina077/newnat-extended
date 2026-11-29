from newnat.language_processors.CStyleProcessor import CStyleProcessor, CStyleParterns


class TsParterns(CStyleParterns):
    OPERAND_PAIRS = {**CStyleParterns.OPERAND_PAIRS, "===": "===", "!==": "!=="}
    INT_DECL = "let"
    FALSE = "false"
    TRUE = "true"
    COMPOUND_OPS = CStyleParterns.COMPOUND_OPS | {"**=", ">>>="}


class TypeScriptProcessor(CStyleProcessor):
    language = "typescript"
    parterns = TsParterns
