# -*- coding: utf-8 -*-
# build_loudness_xlsx.py — сборка отчёта по громкости клипов папки разработчика
# Данные: tools/loudness_results/*.tsv (name, dur_s, lufs_i, dbtp, lra, thresh, OK|ERROR)
import sys, os, glob, re, statistics

# Стили отчёта берутся из скилла xlsx агента ZCode (шаблоны и фабрики)
XLSX_SKILL_DIR = os.path.join(os.path.expanduser("~"), ".zcode", "cli", "plugins", "cache",
                              "zcode-plugins-official", "spreadsheets", "0.2.9", "skills", "xlsx")
for sub in [XLSX_SKILL_DIR, os.path.join(XLSX_SKILL_DIR, "templates")]:
    if sub not in sys.path:
        sys.path.insert(0, sub)
from base import *  # noqa: design tokens + style factories
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.formatting.rule import FormulaRule, DataBarRule
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.pagebreak import Break

RESULTS = r"D:\Coding\PlayListVLS\tools\loudness_results"
OUT     = r"D:\Coding\PlayListVLS\Громкость_клипов.xlsx"

DASHES = "[-\u2013\u2014]"

def parse_artist(fname):
    base = re.sub(r"\.mp4$", "", fname, flags=re.I)
    m = re.match(r"^\s*(.+?)\s*[-\u2013\u2014]\s+.+$", base)
    return m.group(1).strip() if m else None

# ---------- чтение данных ----------
rows, errors = [], []
for path in sorted(glob.glob(os.path.join(RESULTS, "*.tsv"))):
    with open(path, "r", encoding="utf-8") as fh:
        parts = fh.read().rstrip("\n").split("\t")
    if len(parts) < 7:
        continue
    name, dur, i_i, i_tp, i_lra, i_thr, status = parts[:7]
    if status.startswith("ERROR"):
        errors.append((name, status))
        continue
    try:
        rows.append({
            "name": name,
            "artist": parse_artist(name) or "(без исполнителя)",
            "dur": float(dur) if dur else None,
            "i": float(i_i), "tp": float(i_tp),
            "lra": float(i_lra), "thresh": float(i_thr),
        })
    except ValueError:
        errors.append((name, "parse: " + "/".join(parts)))
rows.sort(key=lambda r: r["name"].lower())

n = len(rows)
if n == 0:
    sys.exit("нет данных в " + RESULTS)
med = statistics.median(r["i"] for r in rows)
avg = statistics.fmean(r["i"] for r in rows)
quiet  = sorted(rows, key=lambda r: r["i"])[:10]        # самые тихие
loud   = sorted(rows, key=lambda r: -r["i"])[:10]      # самые громкие
data_start, data_end = 5, 5 + n - 1                    # Клипы!B4:J{data_end}

wb = Workbook()

# ============================================================
# Лист 1: Сводка
# ============================================================
ws = wb.active
ws.title = "Сводка"
setup_sheet(ws, title="Громкость аудио в клипах — сводка", last_col=8)

hdr_row = 4
summary_items = [
    ("Файлов в папке", n, "#,##0"),
    ("Медианная громкость, LUFS", round(med, 2), "0.00"),
    ("Средняя громкость, LUFS", round(avg, 2), "0.00"),
    ("Самый громкий клип, LUFS", round(max(r["i"] for r in rows), 2), "0.00"),
    ("Самый тихий клип, LUFS", round(min(r["i"] for r in rows), 2), "0.00"),
    ("Разброс громкости, дБ", round(max(r["i"] for r in rows) - min(r["i"] for r in rows), 2), "0.00"),
    ("Ошибок замера", len(errors), "#,##0"),
]
for i, (label, val, fmt) in enumerate(summary_items):
    r = hdr_row + 1 + i
    ws.cell(row=r, column=2, value=label)
    c = ws.cell(row=r, column=3, value=val)
    c.number_format = fmt
    style_data_row(ws, row_num=r, col_start=2, col_end=3, row_index=i)

note_row = hdr_row + len(summary_items) + 2
notes = [
    ("LUFS (интегрированная громкость, EBU R128): у стриминговых сервисов норма −14 LUFS, "
     "у вещания −23 LUFS. Отклонение между клипами более ±3 дБ заметно на слух."),
    ("Рекомендация для бара: выровнять клипы к медиане " + f"{med:.1f} LUFS " +
     "(колонка «Отклонение» на листе «Клипы» показывает требуемую поправку)."),
]
for j, text in enumerate(notes):
    rr = note_row + j
    ws.cell(row=rr, column=2, value=text).font = font_caption()
    ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=8)
    ws.cell(row=rr, column=2).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[rr].height = 26

# --- Топ-10 тихих ---
top1 = note_row + 3
ws.cell(row=top1, column=2, value="10 самых тихих клипов").font = font_subheader()
hdr1 = top1 + 1
for col, h in enumerate(["Клип", "Громкость, LUFS", "Поправка, дБ"], start=2):
    ws.cell(row=hdr1, column=col, value=h)
style_header_row(ws, row_num=hdr1, col_start=2, col_end=4)
for i, r in enumerate(quiet):
    rr = hdr1 + 1 + i
    ws.cell(row=rr, column=2, value=r["name"])
    c = ws.cell(row=rr, column=3, value=round(r["i"], 2)); c.number_format = "0.00"
    c = ws.cell(row=rr, column=4, value=round(med - r["i"], 2)); c.number_format = '"+"0.00;-0.00'
    style_data_row(ws, row_num=rr, col_start=2, col_end=4, row_index=i)

# --- Топ-10 громких ---
top2 = hdr1 + 12
ws.cell(row=top2, column=2, value="10 самых громких клипов").font = font_subheader()
hdr2 = top2 + 1
for col, h in enumerate(["Клип", "Громкость, LUFS", "Поправка, дБ"], start=2):
    ws.cell(row=hdr2, column=col, value=h)
style_header_row(ws, row_num=hdr2, col_start=2, col_end=4)
for i, r in enumerate(loud):
    rr = hdr2 + 1 + i
    ws.cell(row=rr, column=2, value=r["name"])
    c = ws.cell(row=rr, column=3, value=round(r["i"], 2)); c.number_format = "0.00"
    c = ws.cell(row=rr, column=4, value=round(med - r["i"], 2)); c.number_format = '"+"0.00;-0.00'
    style_data_row(ws, row_num=rr, col_start=2, col_end=4, row_index=i)

auto_fit_columns(ws, min_width=8, max_width=42, header_row=4, data_start_row=5)
auto_fit_row_heights(ws, header_row=4, data_start_row=5)

# --- Диаграмма: 10 самых тихих (matplotlib-картинка: подписи слева от
#     полос, читаемо; нативную диаграмму LO рисовал поверх полос) ---
ch_row = hdr2 + 12 + 2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

labels = []
for r in quiet:
    song = r["name"].rsplit(".mp4", 1)[0]
    lab = song if len(song) <= 34 else song[:33] + "…"
    labels.append(lab)
vals = [r["i"] for r in quiet]
medv = med

fig, ax = plt.subplots(figsize=(9.5, 5.4), dpi=150)
bars = ax.barh(range(len(vals)), vals,
              color="#" + PRIMARY, height=0.62, zorder=3)
ax.set_yticks(range(len(vals)))
ax.set_yticklabels(labels, fontsize=9)
ax.invert_yaxis()
ax.axvline(medv, color="#" + ACCENT_WARNING, lw=1.6, zorder=4,
           label=f"медиана {medv:.1f} LUFS")
ax.axvline(-14, color="#" + NEUTRAL_600, lw=1.2, ls="--", zorder=4,
           label="норма стриминга −14 LUFS")
ax.set_xlabel("Интегрированная громкость, LUFS", fontsize=10)
ax.set_title("10 самых тихих клипов (LUFS)", fontsize=13, pad=12)
for b, v in zip(bars, vals):
    ax.text(v + 0.3, b.get_y() + b.get_height() / 2, f"{v:.2f}",
            va="center", ha="left", fontsize=8.5, color="#FFFFFF", zorder=5)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.grid(axis="x", color="#" + NEUTRAL_200, zorder=0)
ax.set_xlim(min(vals + [medv, -14]) - 1.5, 0)
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2,
          fontsize=9, framealpha=0.95)  # под областью построения: не перекрывает полосы
fig.tight_layout(pad=2.0)
chart_png = os.path.join(RESULTS, "..", "chart_quiet.png")
fig.savefig(chart_png, dpi=150, bbox_inches="tight", facecolor="white")
plt.close(fig)

from openpyxl.drawing.image import Image as XlImage
from PIL import Image as PILImage
pil = PILImage.open(chart_png)
ow, oh = pil.size
xl_img = XlImage(chart_png)
xl_img.width = 620
xl_img.height = int(oh * 620 / ow)
ws.add_image(xl_img, "B" + str(ch_row + 1))

# --- печатная компоновка: чистые разрывы страниц ---
ws.page_setup.fitToWidth = 1
ws.page_setup.fitToHeight = 0
ws.sheet_properties.pageSetUpPr.fitToPage = True
ws.row_breaks.append(Break(id=top1 - 1))   # «10 самых тихих» — со страницы 2
ws.row_breaks.append(Break(id=top2 - 1))  # «10 самых громких» — со страницы 3
ws.row_breaks.append(Break(id=ch_row))     # диаграмма — целиком на своей странице

# ============================================================
# Лист 2: Клипы (полная таблица)
# ============================================================
ws2 = wb.create_sheet("Клипы")
headers = ["№", "Исполнитель", "Название файла", "Длительность",
           "Громкость, LUFS", "Истинный пик, dBTP", "Диапазон, LU",
           "Отклонение от медианы, дБ", "Рекомендация"]
last_col = len(headers) + 1  # B..J
setup_sheet(ws2, title="Показатели громкости аудио", last_col=last_col)

for col, h in enumerate(headers, start=2):
    ws2.cell(row=4, column=col, value=h)
style_header_row(ws2, row_num=4, col_start=2, col_end=last_col)

med_ref = "Сводка!$C$6"  # медиана (строка 6 на Сводке: 5=файлов, 6=медиана)
for i, r in enumerate(rows):
    rr = data_start + i
    ws2.cell(row=rr, column=2, value=i + 1)
    ws2.cell(row=rr, column=3, value=r["artist"])
    ws2.cell(row=rr, column=4, value=r["name"])
    c = ws2.cell(row=rr, column=5, value=r["dur"] / 86400.0); c.number_format = "[m]:ss"
    c = ws2.cell(row=rr, column=6, value=r["i"]); c.number_format = "0.00"
    c = ws2.cell(row=rr, column=7, value=r["tp"]); c.number_format = "0.00"
    c = ws2.cell(row=rr, column=8, value=r["lra"]); c.number_format = "0.00"
    # живые формулы: отклонение от медианы и рекомендация
    c = ws2.cell(row=rr, column=9, value=f"=F{rr}-{med_ref}")
    c.number_format = "+0.0;-0.0;0.0"
    ws2.cell(row=rr, column=10,
             value=(f'=IF(ABS(I{rr})<=1,"норма",'
                    f'IF(I{rr}>0,"−"&ROUND(ABS(I{rr}),1)&" дБ (сделать тише)",'
                    f'"+"&ROUND(ABS(I{rr}),1)&" дБ (сделать громче)"))'))
    style_data_row(ws2, row_num=rr, col_start=2, col_end=last_col, row_index=i)
    # выравнивание чисел вправо
    for col in (2, 5, 6, 7, 8, 9):
        ws2.cell(row=rr, column=col).alignment = align_number()

ws2.freeze_panes = "C5"
ws2.auto_filter.ref = f"B4:J{data_end}"

# печатная компоновка листа данных: альбомная, в ширину страницы, шапка на каждой странице
ws2.page_setup.orientation = "landscape"
ws2.page_setup.fitToWidth = 1
ws2.page_setup.fitToHeight = 0
ws2.sheet_properties.pageSetUpPr.fitToPage = True
ws2.print_title_rows = "4:4"

# условное форматирование колонки «Отклонение» (только акцентные цвета)
rng = f"I{data_start}:I{data_end}"
ws2.conditional_formatting.add(rng, FormulaRule(
    formula=[f"ABS($I{data_start})>3"],
    fill=PatternFill("solid", fgColor="FDEDEC"),
    font=Font(name=FONT_NAME, color=ACCENT_NEGATIVE)))
ws2.conditional_formatting.add(rng, FormulaRule(
    formula=[f"AND(ABS($I{data_start})>1,ABS($I{data_start})<=3)"],
    fill=PatternFill("solid", fgColor="FEF9E7"),
    font=Font(name=FONT_NAME, color=ACCENT_WARNING)))
ws2.conditional_formatting.add(rng, FormulaRule(
    formula=[f"ABS($I{data_start})<=1"],
    fill=PatternFill("solid", fgColor="E8F5E9"),
    font=Font(name=FONT_NAME, color=ACCENT_POSITIVE)))
# шкала-гистограмма по громкости
ws2.conditional_formatting.add(
    f"F{data_start}:F{data_end}",
    DataBarRule(start_type="min", end_type="max", color=PRIMARY, showValue=True))

auto_fit_columns(ws2, min_width=8, max_width=42, header_row=4, data_start_row=5)
auto_fit_row_heights(ws2, header_row=4, data_start_row=5)

# ============================================================
# Лист 3: Проверка (самоконтроль, живые формулы)
# ============================================================
ws3 = wb.create_sheet("Проверка")
ws3.sheet_properties.tabColor = "FFC000"
setup_sheet(ws3, title="Самопроверка отчёта", last_col=5)
for col, h in enumerate(["Проверка", "Ожидание", "Факт", "Статус"], start=2):
    ws3.cell(row=4, column=col, value=h)
style_header_row(ws3, row_num=4, col_start=2, col_end=5)
err_addendum = f"+{len(errors)}" if errors else ""
checks = [
    ("Строк данных на листе «Клипы»", n, f"=COUNT('Клипы'!F{data_start}:F{data_end})"),
    ("Медиана LUFS совпадает со сводкой", round(med, 2), "=ROUND(Сводка!C6,2)"),
    ("Ошибок замера", len(errors), f"=COUNTA('Клипы'!D{data_start}:D{data_end})-COUNT('Клипы'!F{data_start}:F{data_end})"),
    ("Файлов в папке", 343, f"=COUNT('Клипы'!F{data_start}:F{data_end}){err_addendum}"),
]
for i, (label, expected, actual) in enumerate(checks):
    rr = 5 + i
    ws3.cell(row=rr, column=2, value=label)
    c = ws3.cell(row=rr, column=3, value=expected); c.number_format = "0.00" if isinstance(expected, float) else "General"
    ws3.cell(row=rr, column=4, value=actual)
    ws3.cell(row=rr, column=5, value=f'=IF(C{rr}=ROUND(D{rr},2),"✓ PASS","✗ FAIL")')
    style_data_row(ws3, row_num=rr, col_start=2, col_end=5, row_index=i)
    # числа — вправо (как на остальных листах)
    for col in (3, 4):
        ws3.cell(row=rr, column=col).alignment = align_number()
auto_fit_columns(ws3, min_width=12, max_width=42, header_row=4, data_start_row=5)
auto_fit_row_heights(ws3, header_row=4, data_start_row=5)
ws3.page_setup.fitToWidth = 1
ws3.page_setup.fitToHeight = 0
ws3.sheet_properties.pageSetUpPr.fitToPage = True

if errors:
    ws3.cell(row=5 + len(checks) + 1, column=2, value="Ошибки замера:").font = font_caption()
    for j, (name, st) in enumerate(errors):
        ws3.cell(row=5 + len(checks) + 2 + j, column=2, value=f"{name} — {st}").font = font_caption()

wb.properties.creator = "Z.ai"
wb.save(OUT)
print(f"OK: {OUT}")
print(f"строк: {n}, ошибок: {len(errors)}, медиана: {med:.2f} LUFS, среднее: {avg:.2f} LUFS")
