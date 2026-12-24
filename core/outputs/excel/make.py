"""Make the workbook, recalculate it, validate it, and only then hand it over."""
import tempfile
from pathlib import Path

from core.checks.tieouts import FAIL
from core.outputs.excel.formulas import own_values
from core.outputs.excel.validate import formula_errors, structure_problems, worked_out
from core.outputs.excel.writer import write_workbook


class WorkbookError(ValueError):
    pass


def file_name(as_on) -> str:
    return f"Budget Vs Actual {as_on:%d.%m.%Y}.xlsx"


def make_workbook(lines, config, result, checks, words=None) -> tuple[bytes, list[str]]:
    """The file and any notes for the user."""
    if failed := [c.title for c in checks if c.status == FAIL]:
        raise WorkbookError(f"These checks are still to be fixed or accepted: {', '.join(failed)}")
    with tempfile.TemporaryDirectory() as tmp:
        draft, final, notes = Path(tmp, "draft.xlsx"), Path(tmp, "final.xlsx"), []
        expected = write_workbook(draft, lines, config, result, checks, notes=words)
        values = worked_out(draft)
        if values is None:
            values = own_values(draft)
            notes.append("LibreOffice is not on this computer, so the app worked out the formulas itself." if values else
                         "The formulas could not be tested on this computer. The file shows zeros till you press Enable Editing in Excel.")
        if values is None:
            pass
        elif errors := formula_errors(values):
            raise WorkbookError(f"{len(errors)} formulas do not work: {'; '.join(errors[:5])}")
        elif wrong := [f"{s}!{c} is {values[s, c]:,.2f}, not {v:,.2f}" for (s, c), v in expected.items() if abs(values[s, c] - v) > 0.05]:
            raise WorkbookError(f"{len(wrong)} formulas differ from the app: {'; '.join(wrong[:5])}")
        write_workbook(final, lines, config, result, checks, values, words)
        if problems := structure_problems(final):
            raise WorkbookError(f"The file structure is not right: {'; '.join(problems[:5])}")
        return final.read_bytes(), notes
