import sys
from dataclasses import dataclass
from typing import List, Tuple, Optional
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QGraphicsView, QGraphicsScene, QGraphicsRectItem,
    QGraphicsTextItem, QFileDialog, QMessageBox, QGroupBox, QFormLayout,
    QCheckBox, QSpinBox
)
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QPen, QBrush, QColor, QFont, QPainter, QPdfWriter


# ---------- Модель ----------
@dataclass
class Curtain:
    name: str
    width: float   # см
    height: float  # см
    rotated: bool = False


@dataclass
class PlacedCurtain(Curtain):
    x: float = 0.0  # см
    y: float = 0.0


# ---------- Алгоритм раскроя (Guillotine, Best Short Side Fit) ----------
@dataclass
class FreeRect:
    x: float
    y: float
    w: float
    h: float


def pack_curtains(sheet_w: float, sheet_h: float,
                  curtains: List[Curtain],
                  allow_rotate: bool = True) -> Tuple[List[PlacedCurtain], List[Curtain]]:
    """
    Раскладывает шторы на полотне. Возвращает:
      - список успешно размещённых PlacedCurtain
      - список штор, которые не поместились
    """
    free_rects: List[FreeRect] = [FreeRect(0, 0, sheet_w, sheet_h)]
    placed: List[PlacedCurtain] = []
    failed: List[Curtain] = []

    # Сортируем по убыванию площади — крупные сначала ложатся лучше
    queue = sorted(curtains, key=lambda c: c.width * c.height, reverse=True)

    for c in queue:
        best_rect: Optional[FreeRect] = None
        best_short = float('inf')
        best_long = float('inf')
        best_rot = False
        best_idx = -1

        for idx, fr in enumerate(free_rects):
            for rot in ([False, True] if allow_rotate else [False]):
                cw = c.height if rot else c.width
                ch = c.width if rot else c.height
                if cw > fr.w + 1e-6 or ch > fr.h + 1e-6:
                    continue
                leftover_w = fr.w - cw
                leftover_h = fr.h - ch
                short_side = min(leftover_w, leftover_h)
                long_side = max(leftover_w, leftover_h)
                if short_side < best_short or (short_side == best_short and long_side < best_long):
                    best_short = short_side
                    best_long = long_side
                    best_rect = fr
                    best_idx = idx
                    best_rot = rot

        if best_rect is None:
            failed.append(c)
            continue

        cw = c.height if best_rot else c.width
        ch = c.width if best_rot else c.width if False else c.height  # noqa: просто для ясности
        # правильные размеры:
        cw = c.height if best_rot else c.width
        ch = c.width if best_rot else c.height

        placed.append(PlacedCurtain(
            name=c.name, width=c.width, height=c.height,
            rotated=best_rot,
            x=best_rect.x, y=best_rect.y
        ))

        # Разрезаем свободный прямоугольник на 2 новых (гильотина по большей стороне)
        new_rects = []
        fr = best_rect
        right_w = fr.w - cw
        right_h = ch
        top_w = fr.w
        top_h = fr.h - ch

        if right_w > 0 and right_h > 0:
            new_rects.append(FreeRect(fr.x + cw, fr.y, right_w, right_h))
        if top_w > 0 and top_h > 0:
            new_rects.append(FreeRect(fr.x, fr.y + ch, top_w, top_h))

        free_rects.pop(best_idx)
        free_rects.extend(new_rects)

        # Сливаем перекрывающиеся свободные прямоугольники — упрощённо: удаляем те, что полностью внутри других
        merged = []
        for r in free_rects:
            inside_other = False
            for r2 in free_rects:
                if r is r2:
                    continue
                if (r2.x <= r.x and r2.y <= r.y and
                        r2.x + r2.w >= r.x + r.w and r2.y + r2.h >= r.y + r.h):
                    inside_other = True
                    break
            if not inside_other:
                merged.append(r)
        free_rects = merged

    return placed, failed


# ---------- GUI ----------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Раскрой штор")
        self.resize(1300, 800)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # --- Левая панель: ввод ---
        left = QVBoxLayout()

        sheet_box = QGroupBox("Параметры полотна")
        sheet_form = QFormLayout()
        self.sheet_w = QLineEdit("300")
        self.sheet_h = QLineEdit("280")
        sheet_form.addRow("Ширина полотна (см):", self.sheet_w)
        sheet_form.addRow("Длина полотна (см):", self.sheet_h)
        self.allow_rotate = QCheckBox("Разрешить поворот штор на 90°")
        self.allow_rotate.setChecked(True)
        sheet_form.addRow(self.allow_rotate)
        sheet_box.setLayout(sheet_form)
        left.addWidget(sheet_box)

        # Таблица штор
        curtains_box = QGroupBox("Список штор (шт.)")
        curtains_layout = QVBoxLayout()

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Название", "Ширина (см)", "Длина (см)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        curtains_layout.addWidget(self.table)

        # Быстрый ввод
        quick = QHBoxLayout()
        self.q_name = QLineEdit()
        self.q_name.setPlaceholderText("Название (напр. Штора 1)")
        self.q_w = QLineEdit()
        self.q_w.setPlaceholderText("Ширина")
        self.q_h = QLineEdit()
        self.q_h.setPlaceholderText("Длина")
        btn_add = QPushButton("Добавить")
        btn_add.clicked.connect(self.add_row)
        btn_del = QPushButton("Удалить выбранное")
        btn_del.clicked.connect(self.del_row)
        btn_clear = QPushButton("Очистить")
        btn_clear.clicked.connect(self.clear_rows)
        quick.addWidget(self.q_name)
        quick.addWidget(self.q_w)
        quick.addWidget(self.q_h)
        quick.addWidget(btn_add)
        curtains_layout.addLayout(quick)

        btns = QHBoxLayout()
        btns.addWidget(btn_del)
        btns.addWidget(btn_clear)
        curtains_layout.addLayout(btns)

        curtains_box.setLayout(curtains_layout)
        left.addWidget(curtains_box, stretch=1)

        # Кнопки действий
        btn_cut = QPushButton("🧵 РАСКРОИТЬ")
        btn_cut.setStyleSheet("font-size:16px; padding:10px; background:#4CAF50; color:white;")
        btn_cut.clicked.connect(self.do_cut)
        left.addWidget(btn_cut)

        btn_save = QPushButton("💾 Сохранить PNG")
        btn_save.clicked.connect(self.save_png)
        left.addWidget(btn_save)

        self.status = QLabel("Готово к раскрою")
        self.status.setWordWrap(True)
        left.addWidget(self.status)

        root.addLayout(left, stretch=1)

        # --- Правая панель: холст ---
        self.scene = QGraphicsScene()
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setBackgroundBrush(QColor("#f5f5f5"))
        root.addWidget(self.view, stretch=2)

        # Демо-данные
        self._load_demo()

    def _load_demo(self):
        demo = [
            ("Штора 1", 120, 250),
            ("Штора 2", 120, 250),
            ("Штора 3", 80, 200),
            ("Ламбрекен", 200, 40),
        ]
        for name, w, h in demo:
            self._insert_row(name, w, h)

    def _insert_row(self, name: str, w: float, h: float):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(name))
        self.table.setItem(r, 1, QTableWidgetItem(str(w)))
        self.table.setItem(r, 2, QTableWidgetItem(str(h)))

    def add_row(self):
        name = self.q_name.text().strip() or f"Штора {self.table.rowCount()+1}"
        try:
            w = float(self.q_w.text().replace(',', '.'))
            h = float(self.q_h.text().replace(',', '.'))
        except ValueError:
            QMessageBox.warning(self, "Ошибка", "Введите числовые значения ширины и длины")
            return
        if w <= 0 or h <= 0:
            QMessageBox.warning(self, "Ошибка", "Размеры должны быть положительными")
            return
        self._insert_row(name, w, h)
        self.q_name.clear(); self.q_w.clear(); self.q_h.clear()
        self.q_name.setFocus()

    def del_row(self):
        rows = sorted({ix.row() for ix in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)

    def clear_rows(self):
        self.table.setRowCount(0)

    def _read_curtains(self) -> Tuple[float, float, List[Curtain]]:
        try:
            sw = float(self.sheet_w.text().replace(',', '.'))
            sh = float(self.sheet_h.text().replace(',', '.'))
        except ValueError:
            raise ValueError("Неверные размеры полотна")
        if sw <= 0 or sh <= 0:
            raise ValueError("Размеры полотна должны быть положительными")

        curtains: List[Curtain] = []
        for r in range(self.table.rowCount()):
            name = self.table.item(r, 0).text() if self.table.item(r, 0) else f"Штора {r+1}"
            try:
                w = float(self.table.item(r, 1).text().replace(',', '.'))
                h = float(self.table.item(r, 2).text().replace(',', '.'))
            except (ValueError, AttributeError):
                raise ValueError(f"Строка {r+1}: неверные размеры")
            curtains.append(Curtain(name=name, width=w, height=h))
        return sw, sh, curtains

    def do_cut(self):
        try:
            sw, sh, curtains = self._read_curtains()
        except ValueError as e:
            QMessageBox.critical(self, "Ошибка ввода", str(e))
            return

        if not curtains:
            QMessageBox.information(self, "Пусто", "Добавьте хотя бы одну штору")
            return

        allow_rot = self.allow_rotate.isChecked()
        placed, failed = pack_curtains(sw, sh, curtains, allow_rot)

        self._draw(sw, sh, placed, failed)

        # Статистика
        total_area = sw * sh
        used = sum(c.width * c.height for c in placed)
        waste = total_area - used
        pct = used / total_area * 100 if total_area else 0
        msg = (f"Размещено: {len(placed)} из {len(curtains)}\n"
               f"Использовано: {used:.0f} см² ({pct:.1f}%)\n"
               f"Отходы: {waste:.0f} см²")
        if failed:
            msg += f"\n\n⚠ Не поместились:\n" + "\n".join(
                f"  • {c.name} ({c.width}×{c.height} см)" for c in failed)
        self.status.setText(msg)

    def _draw(self, sw: float, sh: float,
              placed: List[PlacedCurtain], failed: List[Curtain]):
        self.scene.clear()

        # Подбираем масштаб, чтобы всё влезло в 1000 px по большей стороне
        max_px = 1000.0
        scale = max_px / max(sw, sh)

        # Полотно
        sheet = QGraphicsRectItem(0, 0, sw * scale, sh * scale)
        sheet.setBrush(QBrush(QColor("#ffffff")))
        sheet.setPen(QPen(QColor("#333"), 2))
        self.scene.addItem(sheet)

        # Подпись полотна
        sheet_label = QGraphicsTextItem(f"Полотно {sw:g} × {sh:g} см")
        sheet_label.setDefaultTextColor(QColor("#333"))
        f = QFont(); f.setBold(True); f.setPointSize(11)
        sheet_label.setFont(f)
        sheet_label.setPos(0, -30)
        self.scene.addItem(sheet_label)

        # Цвета для штор
        palette = [
            "#A8D5E2", "#F9C784", "#B5E3B5", "#F4B6C2",
            "#C9B1FF", "#FFD6A5", "#90E0EF", "#FFC8DD",
            "#D0F4DE", "#FFE5B4"
        ]

        for i, pc in enumerate(placed):
            # Реальные размеры на холсте (с учётом поворота)
            draw_w = (pc.height if pc.rotated else pc.width) * scale
            draw_h = (pc.width if pc.rotated else pc.height) * scale
            x = pc.x * scale
            y = pc.y * scale

            color = QColor(palette[i % len(palette)])
            rect = QGraphicsRectItem(x, y, draw_w, draw_h)
            rect.setBrush(QBrush(color))
            rect.setPen(QPen(QColor("#222"), 1.5))
            self.scene.addItem(rect)

            # Подпись: название + размеры
            if pc.rotated:
                size_text = f"{pc.height:g}×{pc.width:g}"
            else:
                size_text = f"{pc.width:g}×{pc.height:g}"
            label = f"{pc.name}\n{size_text} см"
            if pc.rotated:
                label += " ↻"

            txt = QGraphicsTextItem(label)
            tf = QFont(); tf.setPointSize(9); tf.setBold(True)
            txt.setFont(tf)
            txt.setDefaultTextColor(QColor("#000"))
            # Центрируем
            br = txt.boundingRect()
            txt.setPos(x + (draw_w - br.width()) / 2,
                       y + (draw_h - br.height()) / 2)
            self.scene.addItem(txt)

            # Отдельные подписи длин сторон сверху и слева (в см)
            top_lbl = QGraphicsTextItem(f"{pc.height if pc.rotated else pc.width:g} см")
            top_lbl.setDefaultTextColor(QColor("#c00"))
            tf2 = QFont(); tf2.setPointSize(8)
            top_lbl.setFont(tf2)
            top_lbl.setPos(x + draw_w / 2 - 20, y - 16)
            self.scene.addItem(top_lbl)

            side_lbl = QGraphicsTextItem(f"{pc.width if pc.rotated else pc.height:g} см")
            side_lbl.setDefaultTextColor(QColor("#006"))
            side_lbl.setFont(tf2)
            side_lbl.setPos(x - 45, y + draw_h / 2 - 10)
            self.scene.addItem(side_lbl)

        # Подпись непоместившихся
        if failed:
            y0 = sh * scale + 20
            t = QGraphicsTextItem("⚠ Не поместились: " +
                                  ", ".join(f"{c.name} ({c.width}×{c.height})" for c in failed))
            t.setDefaultTextColor(QColor("#c00"))
            t.setPos(0, y0)
            self.scene.addItem(t)
            self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-60, -40, 60, 60))
        else:
            self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-60, -40, 60, 60))

        self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def save_png(self):
        if self.scene.items() == []:
            QMessageBox.information(self, "Пусто", "Сначала выполните раскрой")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить PNG", "rasckroj.png",
                                              "PNG (*.png);;PDF (*.pdf)")
        if not path:
            return
        rect = self.scene.sceneRect()
        if path.lower().endswith(".pdf"):
            from PyQt6.QtPrintSupport import QPrinter
            printer = QPrinter(QPrinter.QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
            painter = QPainter(printer)
            self.scene.render(painter)
            painter.end()
        else:
            img = self.scene.render(
                target=None, source=rect
            ) if False else None
            # Проще — через QPixmap
            from PyQt6.QtGui import QImage, QPixmap
            qimg = QImage(int(rect.width()) + 20, int(rect.height()) + 20,
                          QImage.Format.Format_ARGB32)
            qimg.fill(Qt.GlobalColor.white)
            painter = QPainter(qimg)
            self.scene.render(painter, sourceRect=rect.adjusted(-10, -10, 10, 10))
            painter.end()
            qimg.save(path)
        QMessageBox.information(self, "Готово", f"Сохранено: {path}")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()