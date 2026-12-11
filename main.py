import sys
from dataclasses import dataclass
from typing import List, Tuple, Optional
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QGraphicsView, QGraphicsScene, QGraphicsRectItem,
    QGraphicsTextItem, QFileDialog, QMessageBox, QGroupBox, QFormLayout,
    QCheckBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPen, QBrush, QColor, QFont, QPainter, QDoubleValidator


# ---------- Модель ----------
@dataclass
class Curtain:
    name: str
    width: float  # см
    waves: int  # количество волн
    length: float  # см (вычисляется = waves * wave_step)
    rotated: bool = False


@dataclass
class PlacedCurtain(Curtain):
    x: float = 0.0
    y: float = 0.0


# ---------- Алгоритм раскроя ----------
@dataclass
class FreeRect:
    x: float
    y: float
    w: float
    h: float


def pack_curtains(sheet_w: float, sheet_h: float,
                  curtains: List[Curtain],
                  allow_rotate: bool = True) -> Tuple[List[PlacedCurtain], List[Curtain]]:
    free_rects: List[FreeRect] = [FreeRect(0, 0, sheet_w, sheet_h)]
    placed: List[PlacedCurtain] = []
    failed: List[Curtain] = []

    queue = sorted(curtains, key=lambda c: c.width * c.length, reverse=True)

    for c in queue:
        best_rect: Optional[FreeRect] = None
        best_short = float('inf')
        best_long = float('inf')
        best_rot = False
        best_idx = -1

        for idx, fr in enumerate(free_rects):
            for rot in ([False, True] if allow_rotate else [False]):
                cw = c.length if rot else c.width
                ch = c.width if rot else c.length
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

        cw = c.length if best_rot else c.width
        ch = c.width if best_rot else c.length

        placed.append(PlacedCurtain(
            name=c.name, width=c.width, waves=c.waves, length=c.length,
            rotated=best_rot,
            x=best_rect.x, y=best_rect.y
        ))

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
        self.resize(1400, 850)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # --- Левая панель ---
        left = QVBoxLayout()

        # Параметры заказа
        order_box = QGroupBox("Параметры заказа")
        order_form = QFormLayout()

        double_validator = QDoubleValidator(0.0, 999999.0, 2)
        int_validator = QDoubleValidator(0.0, 999999.0, 0)

        self.length_input = QLineEdit("3000")
        self.length_input.setValidator(double_validator)
        self.length_input.setPlaceholderText("Введите длину в см")
        order_form.addRow("Длина полотна (см):", self.length_input)

        self.area_input = QLineEdit("40")
        self.area_input.setValidator(double_validator)
        self.area_input.setPlaceholderText("Введите площадь в м²")
        order_form.addRow("Площадь полотна (м²):", self.area_input)

        self.waves_input = QLineEdit("1100")
        self.waves_input.setValidator(int_validator)
        self.waves_input.setPlaceholderText("Введите количество волн")
        order_form.addRow("Количество волн (всего):", self.waves_input)

        self.wave_step_input = QLineEdit("2.5")
        self.wave_step_input.setValidator(double_validator)
        self.wave_step_input.setPlaceholderText("См на одну волну")
        order_form.addRow("Шаг волны (см):", self.wave_step_input)

        self.width_label = QLabel("Ширина полотна: —")
        self.width_label.setStyleSheet("font-weight: bold; color: #2196F3; padding: 5px;")
        order_form.addRow(self.width_label)

        order_box.setLayout(order_form)
        left.addWidget(order_box)

        # Настройки раскроя
        settings_box = QGroupBox("Настройки раскроя")
        settings_form = QFormLayout()
        self.allow_rotate = QCheckBox("Разрешить поворот штор на 90°")
        self.allow_rotate.setChecked(True)
        settings_form.addRow(self.allow_rotate)
        settings_box.setLayout(settings_form)
        left.addWidget(settings_box)

        # Таблица штор — ТЕПЕРЬ: Название, Ширина, Волн, Длина(авто)
        curtains_box = QGroupBox("Список штор (шт.)")
        curtains_layout = QVBoxLayout()

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Название", "Ширина (см)", "Кол-во волн", "Длина (см, авто)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._on_table_changed)
        curtains_layout.addWidget(self.table)

        # Быстрый ввод
        quick = QHBoxLayout()
        self.q_name = QLineEdit()
        self.q_name.setPlaceholderText("Название")
        self.q_w = QLineEdit()
        self.q_w.setValidator(double_validator)
        self.q_w.setPlaceholderText("Ширина")
        self.q_waves = QLineEdit()
        self.q_waves.setValidator(int_validator)
        self.q_waves.setPlaceholderText("Волн")
        btn_add = QPushButton("Добавить")
        btn_add.clicked.connect(self.add_row)
        btn_del = QPushButton("Удалить")
        btn_del.clicked.connect(self.del_row)
        btn_clear = QPushButton("Очистить")
        btn_clear.clicked.connect(self.clear_rows)
        quick.addWidget(self.q_name)
        quick.addWidget(self.q_w)
        quick.addWidget(self.q_waves)
        quick.addWidget(btn_add)
        curtains_layout.addLayout(quick)

        btns = QHBoxLayout()
        btns.addWidget(btn_del)
        btns.addWidget(btn_clear)
        curtains_layout.addLayout(btns)

        curtains_box.setLayout(curtains_layout)
        left.addWidget(curtains_box, stretch=1)

        # Кнопки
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

        # Флаг чтобы избежать рекурсии при обновлении таблицы
        self._updating_table = False

        # Демо-данные
        self._load_demo()
        self._update_sheet_width()

    def _load_demo(self):
        demo = [
            ("Штора 1", 120, 50),
            ("Штора 2", 120, 50),
            ("Штора 3", 80, 30),
            ("Ламбрекен", 200, 10),
        ]
        for name, w, waves in demo:
            self._insert_row(name, w, waves)

    def _get_wave_step(self) -> float:
        try:
            return float(self.wave_step_input.text().replace(',', '.'))
        except ValueError:
            return 2.5

    def _calc_length(self, waves: int) -> float:
        """Длина шторы = волны × шаг волны"""
        return waves * self._get_wave_step()

    def _calc_waves_from_width(self, width_cm: float) -> int:
        """Автоматический подсчёт волн по ширине (если нужно)"""
        step = self._get_wave_step()
        if step <= 0:
            return 0
        return int(width_cm / step)

    def _update_sheet_width(self):
        try:
            length = float(self.length_input.text().replace(',', '.'))
            area_m2 = float(self.area_input.text().replace(',', '.'))
            area_cm2 = area_m2 * 10000
            width = area_cm2 / length
            self.width_label.setText(f"Ширина полотна: {width:.2f} см")
        except ValueError:
            self.width_label.setText("Ширина полотна: —")

    def _on_table_changed(self, item):
        """При изменении ширины или волн — пересчитываем длину"""
        if self._updating_table:
            return
        row = item.row()
        col = item.column()

        # Если изменилась ширина (col=1) — пересчитываем волны
        if col == 1:
            try:
                w = float(item.text().replace(',', '.'))
                waves = self._calc_waves_from_width(w)
                self._updating_table = True
                waves_item = self.table.item(row, 2)
                if waves_item:
                    waves_item.setText(str(waves))
                length_item = self.table.item(row, 3)
                if length_item:
                    length_item.setText(f"{self._calc_length(waves):.1f}")
                self._updating_table = False
            except ValueError:
                pass

        # Если изменились волны (col=2) — пересчитываем длину
        elif col == 2:
            try:
                waves = int(float(item.text().replace(',', '.')))
                length = self._calc_length(waves)
                self._updating_table = True
                length_item = self.table.item(row, 3)
                if length_item:
                    length_item.setText(f"{length:.1f}")
                self._updating_table = False
            except ValueError:
                pass

    def _insert_row(self, name: str, w: float, waves: int):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(name))
        self.table.setItem(r, 1, QTableWidgetItem(str(w)))
        self.table.setItem(r, 2, QTableWidgetItem(str(waves)))
        length = self._calc_length(waves)
        length_item = QTableWidgetItem(f"{length:.1f}")
        length_item.setFlags(length_item.flags() & ~Qt.ItemFlag.ItemIsEditable)  # нередактируемое
        self.table.setItem(r, 3, length_item)

    def add_row(self):
        name = self.q_name.text().strip() or f"Штора {self.table.rowCount() + 1}"
        try:
            w = float(self.q_w.text().replace(',', '.'))
            waves = int(float(self.q_waves.text().replace(',', '.')))
        except ValueError:
            QMessageBox.warning(self, "Ошибка", "Введите ширину и количество волн")
            return
        if w <= 0 or waves <= 0:
            QMessageBox.warning(self, "Ошибка", "Значения должны быть положительными")
            return
        self._insert_row(name, w, waves)
        self.q_name.clear();
        self.q_w.clear();
        self.q_waves.clear()
        self.q_name.setFocus()

    def del_row(self):
        rows = sorted({ix.row() for ix in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)

    def clear_rows(self):
        self.table.setRowCount(0)

    def _read_curtains(self) -> Tuple[float, float, List[Curtain]]:
        self._update_sheet_width()
        try:
            length = float(self.length_input.text().replace(',', '.'))
            area_m2 = float(self.area_input.text().replace(',', '.'))
            area_cm2 = area_m2 * 10000
            sw = area_cm2 / length
            sh = length
        except ValueError:
            raise ValueError("Неверные параметры полотна")
        if sw <= 0 or sh <= 0:
            raise ValueError("Размеры полотна должны быть положительными")

        curtains: List[Curtain] = []
        for r in range(self.table.rowCount()):
            name = self.table.item(r, 0).text() if self.table.item(r, 0) else f"Штора {r + 1}"
            try:
                w = float(self.table.item(r, 1).text().replace(',', '.'))
                waves = int(float(self.table.item(r, 2).text().replace(',', '.')))
            except (ValueError, AttributeError):
                raise ValueError(f"Строка {r + 1}: неверные значения")
            length = self._calc_length(waves)
            curtains.append(Curtain(name=name, width=w, waves=waves, length=length))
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
        used = sum(c.width * c.length for c in placed)
        waste = total_area - used
        pct = used / total_area * 100 if total_area else 0

        total_waves = sum(c.waves for c in placed)
        try:
            required_waves = int(float(self.waves_input.text().replace(',', '.')))
        except ValueError:
            required_waves = 0

        msg = (f"Размещено: {len(placed)} из {len(curtains)}\n"
               f"Использовано: {used:.0f} см² ({pct:.1f}%)\n"
               f"Отходы: {waste:.0f} см²\n"
               f"Волн в раскрое: {total_waves}")

        if required_waves > 0:
            diff = total_waves - required_waves
            if diff > 0:
                msg += f"\n⚠ Избыток волн: +{diff}"
            elif diff < 0:
                msg += f"\n⚠ Недостаток волн: {diff}"
            else:
                msg += f"\n✓ Волн в норме"

        if failed:
            msg += f"\n\n⚠ Не поместились:\n" + "\n".join(
                f"  • {c.name} ({c.width}×{c.length:.1f} см, {c.waves} волн)" for c in failed)
        self.status.setText(msg)

    def _draw(self, sw: float, sh: float,
              placed: List[PlacedCurtain], failed: List[Curtain]):
        self.scene.clear()

        max_px = 1000.0
        scale = max_px / max(sw, sh)

        sheet = QGraphicsRectItem(0, 0, sw * scale, sh * scale)
        sheet.setBrush(QBrush(QColor("#ffffff")))
        sheet.setPen(QPen(QColor("#333"), 2))
        self.scene.addItem(sheet)

        sheet_label = QGraphicsTextItem(f"Полотно {sw:.1f} × {sh:.1f} см")
        sheet_label.setDefaultTextColor(QColor("#333"))
        f = QFont();
        f.setBold(True);
        f.setPointSize(11)
        sheet_label.setFont(f)
        sheet_label.setPos(0, -30)
        self.scene.addItem(sheet_label)

        palette = [
            "#A8D5E2", "#F9C784", "#B5E3B5", "#F4B6C2",
            "#C9B1FF", "#FFD6A5", "#90E0EF", "#FFC8DD",
            "#D0F4DE", "#FFE5B4"
        ]

        for i, pc in enumerate(placed):
            # Реальные размеры на холсте
            draw_w = (pc.length if pc.rotated else pc.width) * scale
            draw_h = (pc.width if pc.rotated else pc.length) * scale
            x = pc.x * scale
            y = pc.y * scale

            color = QColor(palette[i % len(palette)])
            rect = QGraphicsRectItem(x, y, draw_w, draw_h)
            rect.setBrush(QBrush(color))
            rect.setPen(QPen(QColor("#222"), 1.5))
            self.scene.addItem(rect)

            # Подпись внутри
            if pc.rotated:
                size_text = f"{pc.length:.1f}×{pc.width:g}"
            else:
                size_text = f"{pc.width:g}×{pc.length:.1f}"
            label = f"{pc.name}\n{size_text} см\n{pc.waves} волн"
            if pc.rotated:
                label += " ↻"

            txt = QGraphicsTextItem(label)
            tf = QFont();
            tf.setPointSize(9);
            tf.setBold(True)
            txt.setFont(tf)
            txt.setDefaultTextColor(QColor("#000"))
            br = txt.boundingRect()
            txt.setPos(x + (draw_w - br.width()) / 2,
                       y + (draw_h - br.height()) / 2)
            self.scene.addItem(txt)

            # Подписи размеров снаружи
            # Верхняя сторона — ширина (или длина если повёрнута)
            top_value = pc.length if pc.rotated else pc.width
            top_lbl = QGraphicsTextItem(f"{top_value:g} см")
            top_lbl.setDefaultTextColor(QColor("#c00"))
            tf2 = QFont();
            tf2.setPointSize(8)
            top_lbl.setFont(tf2)
            top_lbl.setPos(x + draw_w / 2 - 20, y - 16)
            self.scene.addItem(top_lbl)

            # Левая сторона — длина (или ширина если повёрнута)
            side_value = pc.width if pc.rotated else pc.length
            side_lbl = QGraphicsTextItem(f"{side_value:.1f} см")
            side_lbl.setDefaultTextColor(QColor("#006"))
            side_lbl.setFont(tf2)
            side_lbl.setPos(x - 50, y + draw_h / 2 - 10)
            self.scene.addItem(side_lbl)

        if failed:
            y0 = sh * scale + 20
            t = QGraphicsTextItem("⚠ Не поместились: " +
                                  ", ".join(f"{c.name} ({c.width}×{c.length:.1f})" for c in failed))
            t.setDefaultTextColor(QColor("#c00"))
            t.setPos(0, y0)
            self.scene.addItem(t)
            self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-60, -40, 60, 60))
        else:
            self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-60, -40, 60, 60))

        self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def save_png(self):
        if not self.scene.items():
            QMessageBox.information(self, "Пусто", "Сначала выполните раскрой")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить", "rasckroj.png",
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
            from PyQt6.QtGui import QImage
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