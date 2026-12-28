"""Read and write opponent distribution workbooks."""
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.data_source import NumDataSource, NumRef
from openpyxl.chart.error_bar import ErrorBars
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from board_reader import CARD_NAMES
from prob_model import fit_model


PARAMETERS = {"deck_id": "Deck ID", "strategy": "Strategy ID",
              "search": "Search parameter", "rare_chance": "Rare chance (raw)"}


def read_profile(path, parameters=None):
    if not path.exists():
        return [], {}, set(), None
    book = load_workbook(path, read_only=True)
    try:
        rows = list(book["Raw data"].iter_rows(min_row=2, values_only=True))
        outstanding, rare, mask = {}, set(), None
        if "Model" in book:
            sheet = book["Model"]
            mask = sheet["B6"].value
            if parameters is not None:
                for i, (key, label) in enumerate(PARAMETERS.items(), 2):
                    if sheet[f"D{i}"].value == label and sheet[f"E{i}"].value is not None:
                        parameters[key] = sheet[f"E{i}"].value
            for name, _, _, lost, owned in sheet.iter_rows(min_row=16, max_col=5, values_only=True):
                if lost:
                    outstanding[name] = lost
                if owned:
                    rare.add(name)
        return rows, outstanding, rare, mask
    finally:
        book.close()


def write_book(path, opponent, rows, outstanding, rare, mask, deck_id=None, parameters=None):
    book = Workbook()
    if deck_id is not None:
        book.properties.identifier = f"ff8-deck-{deck_id}"
    summary = book.active
    summary.title = "Distribution"
    raw = book.create_sheet("Raw data")
    raw.append(["Match ID", "Recorded", "Card", "Level", "Source", "Outcome"])
    for row in rows:
        raw.append(row)
    raw.auto_filter.ref = raw.dimensions
    raw.freeze_panes = "C2"
    summary.freeze_panes = "B5"
    summary.merge_cells("A1:G1")
    summary["A1"] = f"{opponent}  /  Triple Triad"
    summary.row_dimensions[1].height = 32
    summary.merge_cells("A2:G2")
    summary["A2"] = "Share of eligible opening cards. Bars show approximate 95% Wilson intervals per slot."
    summary["A3"] = "Eligible slots"
    summary["B3"] = "=COUNT('Raw data'!D:D)"
    summary["C3"] = "95% z"
    summary["D3"] = "=NORMSINV(0.975)"
    for sheet, widths in [(summary, [25, 12, 14, 14, 14, 13, 13]),
                          (raw, [25, 23, 25, 10, 23, 15])]:
        sheet.sheet_view.showGridLines = False
        for i, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(i)].width = width
    for start, labels, column in [(4, range(1, 11), "D"), (24, CARD_NAMES, "C")]:
        headers = ["Level" if column == "D" else "Card", "Copies", "Probability",
                   "Lower 95%", "Upper 95%", "Minus", "Plus"]
        for col, value in enumerate(headers, 1):
            summary.cell(start, col, value)
        for i, label in enumerate(labels, start + 1):
            summary[f"A{i}"] = label
            summary[f"B{i}"] = f"=COUNTIF('Raw data'!${column}:${column},A{i})"
            summary[f"C{i}"] = f'=IF($B$3=0,"",B{i}/$B$3)'
            for col, sign in (("D", "-"), ("E", "+")):
                summary[f"{col}{i}"] = (
                    f'=IF($B$3=0,"",(B{i}+$D$3^2/2{sign}$D$3*'
                    f'SQRT(B{i}*(1-C{i})+$D$3^2/4))/($B$3+$D$3^2))')
            summary[f"F{i}"] = f'=IF($B$3=0,"",MAX(0,C{i}-D{i}))'
            summary[f"G{i}"] = f'=IF($B$3=0,"",MAX(0,E{i}-C{i}))'
            for cell in summary[i][2:7]:
                cell.number_format = "0.00%"
    summary.conditional_formatting.add("C25:C134", DataBarRule(
        start_type="num", start_value=0, end_type="max", color="75D6C3"))
    add_chart(summary, 5, 14, "Card probability by level", "I4")
    for level in range(1, 11):
        first = 25 + (level - 1) * 11
        add_chart(summary, first, first + 10, f"Level {level} cards", f"I{first}", horizontal=True)
    for sheet, indices in [(summary, [1, 4, 24]), (raw, [1])]:
        for index in indices:
            for cell in sheet[index]:
                cell.fill = PatternFill("solid", fgColor="16344B")
                cell.font = Font(color="FFFFFF", bold=True, size=16 if cell == summary["A1"] else 11)
    model = fit_model(rows, mask)
    sheet = book.create_sheet("Model")
    sheet.freeze_panes = "B16"
    sheet.sheet_view.showGridLines = False
    for col, width in zip("ABCDE", (29, 20, 21, 20, 22)):
        sheet.column_dimensions[col].width = width
    sheet.append([f"{opponent}  /  Ordinary cards"])
    sheet.merge_cells("A1:E1")
    sheet.append(["Inferred distribution", model["inferred"].title()])
    sheet.append(["Eligible cards", len(model["weights"])])
    sheet.append(["Observed slots", model["samples"]])
    sheet.append(["Evidence", "Provisional default" if model["samples"] < 5 * len(model["weights"]) else "Lowest score"])
    sheet.append(["Level mask", model["mask"]])
    for i, (key, label) in enumerate(PARAMETERS.items(), 2):
        sheet[f"D{i}"] = label
        sheet[f"D{i}"].font = Font(bold=True, color="16344B")
        sheet[f"E{i}"] = (parameters or {}).get(key, deck_id if key == "deck_id" else None)
    sheet.append(["Mean level", round(model["mean"], 3), "Normal model SD", round(model["sigma"], 3)])
    sheet.append(["Candidate", "Penalized score"])
    for name, score in model["scores"].items():
        sheet.append([name.title(), round(score, 2)])
    for i, note in enumerate((
        "Lower scores favour a closer fit with fewer parameters. Uniform is the default below five samples per eligible card.",
        "Normal weights follow card level. Empirical weights use individual counts plus 0.25 per eligible card.",
        "The model updates when the script saves. Rare cards follow the game’s ownership and eligibility rules."), 12):
        sheet.merge_cells(f"A{i}:E{i}")
        sheet[f"A{i}"] = note
        sheet[f"A{i}"].alignment = Alignment(wrap_text=True)
        sheet.row_dimensions[i].height = 30
    sheet.append(["Card", "Level", "Model probability", "Unrecovered", "Player rare"])
    for i, name in enumerate(CARD_NAMES):
        sheet.append([name, i // 11 + 1, model["weights"].get(i, 0)/len(model["weights"]),
                      outstanding.get(name, 0), int(name in rare)])
        sheet[f"C{i+16}"].number_format = "0.00%"
    for index in (1, 8, 15):
        for cell in sheet[index]:
            cell.fill = PatternFill("solid", fgColor="16344B")
            cell.font = Font(color="FFFFFF", bold=True)
    book.save(path)


def add_chart(summary, first, last, title, anchor, horizontal=False):
    chart = BarChart()
    chart.type = "bar" if horizontal else "col"
    chart.title = title
    chart.legend = None
    chart.y_axis.numFmt = "0%"
    chart.y_axis.scaling.min = 0
    chart.add_data(Reference(summary, min_col=3, min_row=first, max_row=last))
    chart.set_categories(Reference(summary, min_col=1, min_row=first, max_row=last))
    series = chart.series[0]
    series.graphicalProperties.solidFill = "12847C"
    series.errBars = ErrorBars(errDir="x" if horizontal else "y", errValType="cust", errBarType="both",
        noEndCap=False, spPr=GraphicalProperties(ln=LineProperties(solidFill="172638", w=19050)),
        minus=NumDataSource(numRef=NumRef(f=f"'Distribution'!$F${first}:$F${last}")),
        plus=NumDataSource(numRef=NumRef(f=f"'Distribution'!$G${first}:$G${last}")))
    # Excel's CT_ErrBars sequence requires plus before minus.
    series.errBars.__elements__ = ("errDir", "errBarType", "errValType", "noEndCap",
                                   "plus", "minus", "val", "spPr")
    if horizontal:
        for i in range(first, last + 1):
            summary.row_dimensions[i].height = 29
    chart.width, chart.height = 17, 10
    summary.add_chart(chart, anchor)
