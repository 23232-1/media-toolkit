# -*- coding: utf-8 -*-
"""统一的表格导出（Excel / CSV）。"""

import csv
import os
import tempfile
import datetime

HEADER_BG = "1F3A5F"
TITLE_BG = "16243D"
ZEBRA = "F5F7FB"
BORDER = "D6DCE5"


def _style_sheet(ws, headers, widths, n_rows, start_row=3, formats=None):
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    thin = Side(style="thin", color=BORDER)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    head_fill = PatternFill("solid", fgColor=HEADER_BG)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=start_row, column=c)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[start_row].height = 26

    for i in range(n_rows):
        r = start_row + 1 + i
        fill = PatternFill("solid", fgColor=ZEBRA) if i % 2 else None
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center",
                                       wrap_text=False)
            if fill:
                cell.fill = fill
            if formats and c in formats:
                cell.number_format = formats[c]

    if widths:
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w


def export_xlsx(path, title, headers, rows, widths=None, total_row=None,
                subtitle=None, formats=None):
    """导出带样式的 xlsx，返回实际保存路径。"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    path = str(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "统计"

    ncol = len(headers)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(ncol, 1))
    c = ws.cell(row=1, column=1, value=title)
    c.font = Font(bold=True, size=14, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor=TITLE_BG)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 32

    head_row = 3
    if subtitle:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(ncol, 1))
        c = ws.cell(row=2, column=1, value=subtitle)
        c.font = Font(size=9, color="6B7280")
        c.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[2].height = 18
        head_row = 3
    else:
        head_row = 2

    for i, h in enumerate(headers, start=1):
        ws.cell(row=head_row, column=i, value=h)

    for r, row in enumerate(rows, start=head_row + 1):
        for i, v in enumerate(row, start=1):
            cell = ws.cell(row=r, column=i, value=v)
            if formats and i in formats:
                cell.number_format = formats[i]

    _style_sheet(ws, headers, widths, len(rows), start_row=head_row,
                 formats=formats)

    next_row = head_row + len(rows) + 1
    if total_row:
        bold = Font(bold=True, size=10, color="17365D")
        fill = PatternFill("solid", fgColor="E8EEF7")
        for i, v in enumerate(total_row, start=1):
            if v is None:
                continue
            c = ws.cell(row=next_row, column=i, value=v)
            c.font = bold
            c.fill = fill
            if formats and i in formats:
                c.number_format = formats[i]
            c.alignment = Alignment(horizontal="center", vertical="center")

    ws.freeze_panes = ws.cell(row=head_row + 1, column=1)
    if rows:
        ws.auto_filter.ref = "%s%d:%s%d" % (
            "A", head_row,
            get_column_letter(ncol), head_row + len(rows),
        )

    try:
        wb.save(path)
        return path
    except PermissionError:
        # 目标被占用时另存一份带时间戳的副本
        stem, ext = os.path.splitext(path)
        alt = "%s_%s%s" % (stem, datetime.datetime.now().strftime("%H%M%S"), ext)
        wb.save(alt)
        return alt


def export_csv(path, headers, rows):
    path = str(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    try:
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(headers)
            for row in rows:
                w.writerow(row)
        return path
    except PermissionError:
        stem, ext = os.path.splitext(path)
        alt = "%s_%s%s" % (stem, datetime.datetime.now().strftime("%H%M%S"), ext)
        with open(alt, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(headers)
            for row in rows:
                w.writerow(row)
        return alt


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
