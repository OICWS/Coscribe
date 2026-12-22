"""Compile PowerPoint equations to Office Math XML."""

from ._native_formula import (
    FormulaCompileError,
    compile_latex_to_inline_omml,
    compile_latex_to_omml,
)

__all__ = ["FormulaCompileError", "compile_latex_to_inline_omml", "compile_latex_to_omml"]
