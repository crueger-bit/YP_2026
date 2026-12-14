import os
import sys
from datetime import datetime, timedelta, date
from decimal import Decimal
from collections import Counter

import psycopg
from PySide6 import QtCore, QtGui, QtWidgets
from auth import authenticate, make_hash
from db import Store, money, percent, quantity, cents, line_amount, sale_totals, return_share

BG = '#ffffff'
INK = '#20242b'
LINE = '#e1e3e7'
FONT = 'Segoe UI'

STYLESHEET = '''
QWidget { color: #20242b; }
QComboBox QAbstractItemView::item { color: #20242b; background: #ffffff; padding: 4px 8px; min-height: 24px; }
QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover { color: #20242b; background: #e3e9f0; }
QWidget[role="root"] { background: #f3f4f6; }
QDialog, QMessageBox, QInputDialog, QComboBoxPrivateContainer { background-color: #ffffff; color: #20242b; }
QFrame[role="canvas"] { background: #f3f4f6; }
QFrame[role="card"] { background: white; border: 1px solid #e1e3e7; border-radius: 12px; }
QFrame[role="header"], QFrame[role="sidebar"] { background: white; }
QFrame[role="workspace"] { background: white; border: none; }
QLabel { background: transparent; }
QLabel[role="muted"] { color: #71757d; }
QLabel[role="total"] { color: #303b4b; background: #f1f3f5; border: 1px solid #e1e5ea; border-radius: 8px; padding: 7px 12px; }
QPushButton { background: white; border: 1px solid #d7dbe1; border-radius: 6px; padding: 5px 12px; min-height: 20px; }
QPushButton:hover { background: #f2f3f5; border-color: #b7bec8; }
QPushButton:pressed { background: #e7e9ed; }
QPushButton:focus { border-color: #61738c; }
QPushButton[role="primary"] { color: white; background: #303b4b; border: 1px solid #303b4b; font-weight: 600; }
QPushButton[role="primary"]:hover { background: #263242; border-color: #263242; }
QPushButton[role="primary"]:pressed { background: #202a37; }
QPushButton[role="danger"] { color: #a72c37; background: #fff5f5; border-color: #f0d3d6; }
QPushButton[role="danger"]:hover { background: #fce5e8; border-color: #dfaab0; }
QPushButton[role="nav"] { text-align: left; border: 1px solid transparent; padding: 7px 12px; background: transparent; color: #555d68; }
QPushButton[role="nav"]:hover { background: transparent; border-color: #dfe3e9; color: #20242b; }
QPushButton[role="selected"] { text-align: left; border: 1px solid #dfe3e9; padding: 7px 12px; background: #e8ebf0; color: #263242; font-weight: 600; }
QPushButton[role="selected"]:hover { background: #e0e5ec; }
QPushButton:disabled { background: #f0f1f3; color: #a3a8b0; border-color: #e0e3e8; }
QLineEdit, QComboBox { background: white; border: 1px solid #d7dbe1; border-radius: 7px; padding: 4px 9px; min-height: 18px; selection-background-color: #303b4b; selection-color: #ffffff; }
QLineEdit:focus, QComboBox:focus { border-color: #303b4b; }
QLineEdit:read-only, QLineEdit:disabled, QComboBox:disabled { background: #f3f4f6; color: #697383; }
QComboBox { padding-right: 31px; }
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 28px; border: none; }
QComboBox::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView { background: white; color: #20242b; selection-background-color: #e3e9f0; selection-color: #20242b; border: 1px solid #d7dbe1; padding: 4px; outline: 0; }
QTableView { background: white; alternate-background-color: #f8f9fb; border: 1px solid #e1e3e7; border-radius: 7px; gridline-color: #edf0f3; selection-background-color: #e8ecf2; selection-color: #303b4b; outline: 0; }
QTableView::item { padding: 5px; border-bottom: 1px solid #f0f1f3; }
QTableView::item:selected { background: #e8ecf2; color: #20242b; }
QHeaderView::section { background: #f0f2f5; color: #555d68; padding: 8px 6px; font-weight: 600; border: none; border-bottom: 1px solid #e1e3e7; }
QCheckBox { spacing: 9px; padding: 5px 2px; }
QCheckBox::indicator { width: 18px; height: 18px; }
QScrollBar:vertical { background: #f3f4f6; width: 10px; margin: 0; }
QScrollBar:horizontal { background: #f3f4f6; height: 10px; margin: 0; }
QScrollBar::handle { background: #c4c9d0; border-radius: 4px; min-width: 24px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: #e8ebef; }
QToolTip { background: #303b4b; color: white; border: 0; padding: 6px; }
'''

ALIGN = QtCore.Qt.AlignmentFlag
SIZE = QtWidgets.QSizePolicy.Policy


def setup_style():
    app = QtWidgets.QApplication.instance()
    if hasattr(app.styleHints(), 'setColorScheme'):
        app.styleHints().setColorScheme(QtCore.Qt.ColorScheme.Light)
    app.setStyle('Fusion')
    app.setFont(QtGui.QFont(FONT, 10))
    palette = QtGui.QPalette()
    for role, color in {'Window': BG, 'WindowText': INK, 'Base': BG,
                        'AlternateBase': '#f8f9fb', 'Text': INK, 'Button': BG,
                        'ButtonText': INK, 'Highlight': '#e3e9f0',
                        'HighlightedText': INK, 'ToolTipBase': '#303b4b',
                        'ToolTipText': BG}.items():
        palette.setColor(getattr(QtGui.QPalette.ColorRole, role), QtGui.QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)


def set_role(widget, role):
    widget.setProperty('role', role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def pair(value):
    if isinstance(value, (list, tuple)):
        return int(value[0]), int(value[-1])
    return int(value or 0), int(value or 0)


def margins(value):
    if isinstance(value, (tuple, list)) and len(value) == 4:
        return tuple(map(int, value))
    x,y = pair(value)
    return x,y,x,y


def layout_for(parent, kind):
    layout = parent.layout()
    if layout is None:
        layout = kind(parent)
        layout.setContentsMargins(*getattr(parent, 'padding', (0, 0, 0, 0)))
        layout.setSpacing(0)
        if isinstance(layout, QtWidgets.QBoxLayout):
            layout.addStretch(1)
    return layout


def padded(widget, padx, pady):
    left, right = pair(padx)
    top, bottom = pair(pady)
    if not any((left, top, right, bottom)):
        return widget
    box = QtWidgets.QWidget(widget.parentWidget())
    layout = QtWidgets.QVBoxLayout(box)
    layout.setContentsMargins(left, top, right, bottom)
    layout.addWidget(widget)
    return box


def place(widget, side='top', fill='', expand=False, anchor='center', padx=0, pady=0):
    layout = layout_for(widget.parentWidget(), QtWidgets.QHBoxLayout if side in ('left', 'right') else QtWidgets.QVBoxLayout)
    box = padded(widget, padx, pady)
    horizontal = isinstance(layout, QtWidgets.QHBoxLayout)
    wrapped = isinstance(widget, QtWidgets.QLabel) and widget.wordWrap()
    wide = fill in ('x', 'both') or wrapped
    if horizontal:
        box.setSizePolicy(SIZE.Expanding if expand else SIZE.Maximum, SIZE.Expanding if fill in ('y', 'both') else SIZE.Preferred)
        align = ALIGN(0) if fill in ('y', 'both') else ALIGN.AlignVCenter
    else:
        box.setSizePolicy(SIZE.Expanding if wide else SIZE.Preferred, SIZE.Expanding if expand else SIZE.Maximum)
        align = ALIGN(0) if wide else {'e': ALIGN.AlignRight, 'center': ALIGN.AlignHCenter}.get(anchor, ALIGN.AlignLeft)
    if isinstance(widget, QtWidgets.QLabel):
        widget.setSizePolicy(SIZE.Expanding if wide else SIZE.Preferred, SIZE.Minimum if wrapped else SIZE.Fixed)
    gap = next(i for i in range(layout.count()) if layout.itemAt(i).spacerItem() is not None)
    layout.insertWidget(gap + int(side in ('bottom', 'right')), box, int(expand), align)
    gap += int(side not in ('bottom', 'right'))
    layout.setStretch(gap, int(not any(layout.stretch(i) for i in range(layout.count()) if i != gap)))
    return widget


def place_grid(widget, row=0, column=0, columnspan=1, sticky='', padx=0, pady=0):
    layout = layout_for(widget.parentWidget(), QtWidgets.QGridLayout)
    align = ALIGN(0)
    if not {'e', 'w'} <= set(sticky):
        align |= ALIGN.AlignLeft if 'w' in sticky else ALIGN.AlignRight if 'e' in sticky else ALIGN.AlignHCenter
    if not {'n', 's'} <= set(sticky):
        align |= ALIGN.AlignTop if 'n' in sticky else ALIGN.AlignBottom if 's' in sticky else ALIGN.AlignVCenter
    layout.addWidget(padded(widget, padx, pady), row, column, 1, columnspan, align)
    return widget


def set_column(parent, index, weight=0, minsize=0):
    layout = layout_for(parent, QtWidgets.QGridLayout)
    layout.setColumnStretch(index, weight)
    layout.setColumnMinimumWidth(index, minsize)


def clear(parent):
    layout = parent.layout()
    if layout is not None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        if isinstance(layout, QtWidgets.QBoxLayout):
            layout.addStretch(1)


def panel(parent, width=None, height=None, bg=None, padding=0, style=None):
    widget = QtWidgets.QFrame(parent)
    widget.padding = margins(padding)
    if width is not None:
        widget.setFixedWidth(width)
    if height is not None:
        widget.setFixedHeight(height)
    if bg:
        widget.setStyleSheet('background: ' + bg + ';')
    if style:
        widget.setProperty('role', style)
    return widget


def label(parent, text='', size=10, bold=False, style=None, wrap=False):
    widget = QtWidgets.QLabel(str(text), parent)
    widget.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    widget.setFont(QtGui.QFont(FONT,size,QtGui.QFont.Weight.Bold if bold else QtGui.QFont.Weight.Normal))
    if style:
        widget.setProperty('role', style)
    widget.setWordWrap(wrap)
    return widget


def entry(parent, value='', readonly=False, show=None):
    field = QtWidgets.QLineEdit(fmt(value), parent)
    field.setMinimumWidth(45)
    field.setSizePolicy(SIZE.Expanding, SIZE.Fixed)
    field.setReadOnly(readonly)
    if show:
        field.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
    return field


class Combo(QtWidgets.QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pen = QtGui.QPen(QtGui.QColor('#555d68' if self.isEnabled() else '#a3a8b0'), 1.6)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        x, y = self.width() - 15, self.height() / 2
        painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(x-4, y-2),
            QtCore.QPointF(x, y+2), QtCore.QPointF(x+4, y-2)]))

    def __init__(self, parent, choices):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setSizePolicy(SIZE.Expanding, SIZE.Fixed)
        self.setMinimumWidth(75)
        self.setMaxVisibleItems(15)
        view = self.view()
        view.setUniformItemSizes(True)
        view.setTextElideMode(QtCore.Qt.TextElideMode.ElideNone)
        view.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.set_choices(choices)

    def set_choices(self, choices):
        self.clear()
        if isinstance(choices, dict):
            for text, value in choices.items():
                self.addItem(str(text), value)
        else:
            self.addItems(list(map(str, choices)))


def fill_text(fields, values):
    for field, value in zip(fields, values):
        field.setText(fmt(value))


def checkbox(parent, text, checked=False):
    widget = QtWidgets.QCheckBox(text, parent)
    widget.setChecked(checked)
    widget.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    return widget


class TableModel(QtCore.QAbstractTableModel):
    numeric = {'purchase','price','stock','reserved','available','qty','quantity','amount','sum','paid','used','earned','money','balance','purchases','positions','sold','returned','disc'}

    def __init__(self, columns, parent):
        super().__init__(parent)
        self.columns = columns
        self.records = []
        self.rows = []

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self.rows) and 0 <= index.column() < len(self.columns)):
            return None
        if role in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            return self.rows[index.row()][index.column()]
        if role == QtCore.Qt.ItemDataRole.TextAlignmentRole and self.columns[index.column()][0] in self.numeric:
            return int(ALIGN.AlignRight | ALIGN.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole and orientation == QtCore.Qt.Orientation.Horizontal and 0 <= section < len(self.columns):
            return self.columns[section][1]
        return None

    def replace(self, records, display):
        records = list(records)
        rows = [tuple(map(fmt, display(row) if display else row)) for row in records]
        self.beginResetModel()
        self.records = records
        self.rows = rows
        self.endResetModel()


class DataTable(QtWidgets.QTableView):
    def __init__(self,parent,columns,rows):
        super().__init__(parent)
        self._last_width=0
        self.setModel(TableModel(columns, self))
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(28)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setMinimumHeight(62 if rows<=5 else 85)
        self.setSizePolicy(SIZE.Expanding,SIZE.Expanding)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setMinimumSectionSize(55)
        self.verticalScrollBar().rangeChanged.connect(lambda *_: self._fit())
        self._fit()

    def _fit(self):
        avail=self.viewport().width()
        if avail == self._last_width or avail < 100:
            return
        self._last_width=avail
        font=QtGui.QFontMetrics(self.horizontalHeader().font())
        columns = self.model().columns
        mins = [max(60, font.horizontalAdvance(c[1]) + 18) for c in columns]
        pref = [max(c[2], m) for c, m in zip(columns, mins)]
        minimum, preferred = sum(mins), sum(pref)
        widths = mins
        if avail >= preferred:
            widths = [round(v * avail / preferred) for v in pref]
        elif avail > minimum:
            factor = (avail - minimum) / (preferred - minimum)
            widths = [round(m + (p-m)*factor) for m,p in zip(mins,pref)]
        if avail >= minimum:
            widths[-1] += avail - sum(widths)
        for i, width in enumerate(widths):
            self.setColumnWidth(i, width)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self._fit()

    def on_selection(self, callback):
        self.selectionModel().selectionChanged.connect(lambda *_: callback())

    def selected_index(self):
        indexes = self.selectionModel().selectedRows()
        return indexes[0].row() if indexes else None

    def chosen(self):
        index = self.selected_index()
        if index is None:
            raise ValueError('Сначала выберите запись в таблице')
        return self.model().records[index]

    def set_rows(self, records, display=None, keep_selection=False):
        index = self.selected_index() if keep_selection else None
        selection = self.selectionModel()
        previous = selection.blockSignals(True)
        try:
            self.model().replace(records, display)
        finally:
            selection.blockSignals(previous)
        if index is not None and index < self.model().rowCount():
            self.selectRow(index)


def message(title, text, parent=None, error=False, question=False):
    owner = parent or QtWidgets.QApplication.activeWindow()
    box = QtWidgets.QMessageBox(owner)
    box.setWindowTitle(title)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setText(str(text))
    icons = QtWidgets.QMessageBox.Icon
    roles = QtWidgets.QMessageBox.ButtonRole
    box.setIcon(icons.Question if question else icons.Critical if error else icons.Information)
    if question:
        yes = box.addButton('Да', roles.YesRole)
        no = box.addButton('Нет', roles.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() == yes
    box.addButton('ОК', roles.AcceptRole)
    box.exec()


def ask_password(title, text, parent):
    dialog = QtWidgets.QInputDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText(text)
    dialog.setOkButtonText('ОК')
    dialog.setCancelButtonText('Отмена')
    dialog.setTextEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
    return dialog.textValue() if dialog.exec() else None


def add_panel(parent, padding=0, style=None, width=None, **layout):
    return place(panel(parent, padding=padding, style=style, width=width), **layout)


def add_table(parent, columns, rows=14, records=None, pady=0):
    table = place(DataTable(parent, columns, rows), fill='both', expand=True, pady=pady)
    if records is not None:
        table.set_rows(records)
    return table


def fmt(value):
    if value is None:
        return ''
    if isinstance(value, Decimal):
        return f'{value:.2f}'
    if isinstance(value, datetime):
        return value.strftime('%d.%m.%Y %H:%M')
    if isinstance(value, date):
        return value.strftime('%d.%m.%Y')
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    return str(value)


def button(parent, text, command, style=None, enabled=True):
    if style is None:
        if text.startswith(('Удалить', 'Отменить резерв', 'Блокировать')):
            style = 'danger'
        elif text.startswith(('Добавить', 'Создать', 'Сохранить', 'Оформить', 'Сформировать', 'Продать', 'Войти')) or text == 'Найти':
            style = 'primary'
    widget = QtWidgets.QPushButton(text, parent)
    widget.setAutoDefault(False)
    widget.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(lambda checked=False: command())
    widget.setProperty('role', style or '')
    widget.setEnabled(enabled)
    return widget


def actions_in(parent, actions, enabled=True, guard=None):
    layout_for(parent, QtWidgets.QHBoxLayout).setSpacing(8)
    for text, command in actions:
        callback = (lambda fn=command: guard(fn)) if guard else command
        place(button(parent, text, callback, enabled=enabled), side='left')


def form_field(parent, widget, title, col, weight=1, width=None, row=0, span=1):
    layout = layout_for(parent, QtWidgets.QGridLayout)
    layout.setHorizontalSpacing(10)
    layout.setVerticalSpacing(4)
    set_column(parent, col, weight, width or 0)
    layout.addWidget(label(parent, title), row * 2, col, 1, span, ALIGN.AlignLeft)
    layout.addWidget(widget, row * 2 + 1, col, 1, span, ALIGN.AlignVCenter)
    return widget


def text_field(parent, title, row, col=0, value='', readonly=False, **layout):
    return form_field(parent, entry(parent, value, readonly=readonly), title, col, row=row, **layout)


def choice_field(parent, title, row, col, options, selected=None, **layout):
    widget = Combo(parent, options)
    if selected is not None:
        widget.setCurrentText(str(selected))
    return form_field(parent, widget, title, col, row=row, **layout)


def text_fields(parent, fields, columns=1, readonly=False):
    controls = []
    for index, (title, value) in enumerate(fields):
        row, col = divmod(index, columns)
        controls.append(text_field(parent, title, row, col, value, readonly))
    return controls


def matches(query, row, indexes):
    return any(query in str(row[i] or '').casefold() for i in indexes)


def edit_draft(table, records, values, redraw, edit=False):
    if edit:
        row = table.chosen()
        row.update(values(row))
    else:
        records.append(values())
    redraw()


def remove_selected(table, records, redraw):
    records.remove(table.chosen())
    redraw()


def search_field(bar, padding=0):
    return place(entry(bar), side='left', fill='x', expand=True, padx=padding)


def reset_search(field, refresh, filters=()):
    field.clear()
    for control in filters:
        control.setCurrentIndex(0)
    refresh()


def search_controls(bar, field, refresh, filters=()):
    actions_in(bar, [('Найти', refresh), ('Сбросить', lambda: reset_search(field, refresh, filters))])
    field.returnPressed.connect(refresh)
    for control in filters:
        control.activated.connect(lambda *_: refresh())


def parse_date(value, with_time=False):
    pattern = '%d.%m.%Y %H:%M' if with_time else '%d.%m.%Y'
    try:
        return datetime.strptime(value.strip(), pattern)
    except ValueError:
        example = '27.11.2026 15:30' if with_time else '27.11.2026'
        raise ValueError(f'Введите дату в формате {example}') from None


class StockError(ValueError):
    def __init__(self, records):
        super().__init__('Недостаточно доступного количества')
        self.records = records


class App:
    def __init__(self, root, store):
        self.root=root
        self.store=store
        self.user=None
        self.page_name = ''
        self.root.setWindowTitle('Магазин одежды')
        self.root.setMinimumSize(1060, 600)
        self.login()

    def safe(self, action, parent=None):
        try:
            return action()
        except StockError as e:
            self.stock_warning(e.records)
        except psycopg.Error as e:
            messages={
                '23505':'Такая запись уже существует. Проверьте артикул, название или логин.',
                '23503':'Запись используется в других операциях. Удалить или изменить связь нельзя.',
                '42501':'Недостаточно прав в PostgreSQL. Проверьте права роли подключения.',
                '23502':'Заполните все обязательные поля.',
                '23514':'Введённые данные не соответствуют ограничениям. Проверьте значения.',
                '22001':'Введённый текст слишком длинный. Сократите его.',
                '22003':'Число слишком большое. Уменьшите значение.',
                '40001':'Данные изменились во время операции. Повторите её.',
                '40P01':'Одновременно выполнялась другая операция. Повторите попытку.'}
            state = e.sqlstate or ''
            msg = messages.get(state, 'Не удалось сохранить или получить данные. Повторите операцию.')
            if not state or state.startswith('08') or state == '57P01':
                msg = 'Нет подключения к PostgreSQL. Проверьте сервер и повторите операцию.'
            elif state == 'P0001':
                msg = e.diag.message_primary or msg
            message('Ошибка базы данных',msg,parent=parent or self.root, error=True)
        except (ValueError, PermissionError, OSError, TypeError, KeyError) as e:
            message('Ошибка',str(e),parent=parent or self.root, error=True)
        return None

    def dialog(self, title, width=850, height=690):
        owner = QtWidgets.QApplication.activeModalWidget() or self.root
        window = QtWidgets.QDialog(owner)
        window.setWindowTitle(title)
        window.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
        window.finished.connect(window.deleteLater)
        screen = self.root.screen().availableGeometry()
        window.resize(min(width, screen.width()-70), min(height, screen.height()-110))
        window.setMinimumSize(min(670, window.width()), min(470, window.height()))
        body = add_panel(window, padding=18, style='workspace', fill='both', expand=True)
        if title != 'История поставок':
            place(label(body, title, 18, True), anchor='w', pady=(0,8))
            place(panel(body, height=1, bg=LINE), fill='x', pady=(0,10))
        QtCore.QTimer.singleShot(0, window.show)
        return window, body

    def stock_warning(self, records):
        win, frame = self.dialog('Ошибка количества', 980, 450)
        place(label(frame,'Недостаточно доступного количества',14,True), anchor='w',pady=(0,8))
        place(label(frame,text='Уменьшите количество или измените состав продажи. Доступно = остаток за вычетом резерва.',wrap=True), fill='x',pady=(0,10))
        table = add_table(frame,[('name','Товар / вариант',320),('qty','Запрошено',120),('stock','Остаток',100),('reserved','Резерв',100),('available','Доступно',110)],rows=3)
        table.set_rows(records)
        place(button(frame,'Назад к продаже',win.reject), anchor='w',pady=(10,0))

    def field_buttons(self, parent, save, close, window=None, title='Сохранить', margin=12):
        bar = add_panel(parent, fill='x', pady=(margin, 0))
        self.safe_actions(bar, [(title, save), ('Отмена', close)], window)

    def login(self):
        self.user = None
        clear(self.root)
        card = panel(self.root, style='card', padding=(34, 32))
        root_layout = layout_for(self.root, QtWidgets.QVBoxLayout)
        card.setFixedWidth(490)
        root_layout.addWidget(card, 0, ALIGN.AlignHCenter)
        root_layout.setStretch(0, 1)
        root_layout.addStretch(1)
        layout = QtWidgets.QVBoxLayout(card)
        layout.setContentsMargins(*card.padding)
        layout.setSpacing(10)
        layout.addWidget(label(card, 'Магазин одежды', 23, True))
        layout.addWidget(label(card, 'Вход', 15, True))
        login, secret = entry(card), entry(card, show='*')
        for title, field in [('Логин', login), ('Пароль', secret)]:
            layout.addWidget(label(card, title))
            field.setMinimumHeight(40)
            layout.addWidget(field)
        error = label(card, wrap=True)
        error.setStyleSheet('color: #a72c37;')
        error.hide()
        layout.addWidget(error)

        def submit():
            try:
                if not login.text().strip() or not secret.text():
                    raise ValueError('Введите логин и пароль')
                self.user = authenticate(self.store, login.text(), secret.text())
                if not self.user:
                    secret.clear()
                    secret.setFocus()
                    raise ValueError('Ошибка входа: неверный логин или пароль, либо учётная запись заблокирована.')
                self.shell()
                self.show('Товары')
                return
            except psycopg.Error:
                error.setText('Нет подключения к PostgreSQL. Проверьте сервер и пароль clothes_app.')
            except ValueError as exc:
                error.setText(str(exc))
            error.show()

        submit_button = button(card, 'Войти', submit)
        submit_button.setMinimumHeight(38)
        layout.addWidget(submit_button, 0, ALIGN.AlignLeft)
        login.returnPressed.connect(secret.setFocus)
        secret.returnPressed.connect(submit)
        login.setFocus()

    def shell(self):
        clear(self.root)
        head = add_panel(self.root, padding=(24,10), style='header', fill='x')
        place(label(head,'Магазин одежды',17,True), side='left')
        place(button(head,'Выйти',self.login), side='right')
        identity = add_panel(head, style='header', side='right', padx=18)
        place(label(identity,self.user['name'],10,True), anchor='e')
        place(label(identity,text=self.user['role'],style='muted',size=9), anchor='e')
        place(panel(self.root, height=1, bg=LINE), fill='x')
        area = add_panel(self.root, style='canvas', fill='both', expand=True)
        self.side = add_panel(area, width=218, padding=(13,16), style='sidebar', side='left', fill='y')
        place(panel(area,width=1,bg=LINE), side='left',fill='y')
        self.content = add_panel(area, padding=(20,14), style='workspace', side='left', fill='both', expand=True)
        self.pages = {
            'Товары': self.products,
            'Продажи': lambda: self.transaction_page('Продажа', self.sales_history),
            'Возвраты': self.returns,
            'Резервы': self.reservations,
            'Покупатели': self.customers,
        }
        if self.admin:
            self.pages.update({
                'Поставки': lambda: self.transaction_page('Поставка', self.supplies_history),
                'Настройки': self.settings,
                'Отчёты': self.reports,
                'Учётные записи': self.accounts,
            })
        self.nav = {}

        for title in self.pages:
            if title == 'Поставки':
                place(panel(self.side,height=1,bg=LINE), fill='x',padx=12,pady=(9,9))
            nav_button = button(self.side, title, lambda title=title: self.show(title), style='nav')
            self.nav[title] = place(nav_button, fill='x', pady=3)

    @property
    def admin(self):
        return bool(self.user and self.user['role']=='Администратор')

    @property
    def uid(self):
        return self.user['id']

    def show(self, name):
        if name not in self.pages:
            return
        self.page_name=name
        for section,b in self.nav.items():
            set_role(b, 'selected' if section==name else 'nav')
        clear(self.content)
        place(label(self.content, name, 21, True), anchor='w', pady=(0,6))
        place(panel(self.content, height=1, bg=LINE), fill='x', pady=(0,8))
        self.safe(self.pages[name])

    def finish(self, window, section):
        if window is not self.root:
            window.reject()
        self.show(section)

    def toolbar(self):
        return add_panel(self.content, fill='x',pady=(0,8))

    def panels(self, parent, left_min, right_min, gap, editor_padding=False):
        set_column(parent, 0, weight=3, minsize=left_min)
        set_column(parent, 2, weight=2, minsize=right_min)
        layout_for(parent, QtWidgets.QGridLayout).setRowStretch(0, 1)
        left = place_grid(panel(parent), row=0, column=0, sticky='nsew', padx=(0, gap))
        place_grid(panel(parent, width=1, bg=LINE), row=0, column=1, sticky='ns')
        right = panel(parent, padding=(gap,0,0,0) if editor_padding else 0)
        place_grid(right, row=0, column=2, sticky='nsew', padx=0 if editor_padding else (gap,0))
        return left, right

    def history_table(self, title, records, columns, width, height):
        _, frame = self.dialog(title, width, height)
        add_table(frame, columns, records=records)

    def action_button(self, parent, text, action, window=None):
        return button(parent, text, lambda: self.safe(action, window))

    def safe_actions(self, parent, actions, window=None, enabled=True):
        actions_in(parent, actions, enabled, lambda fn: self.safe(fn, window))

    def record_field(self, parent, title, rows, row, col, empty=False, selected=None):
        counts = Counter(str(r[1]) for r in rows)
        options = {'Не выбран': None} if empty else {}
        for r in rows:
            text = str(r[1])
            if counts[text] > 1:
                detail = r[2] if len(r) > 2 and r[2] else f'запись {r[0]}'
                text += f' ({detail})'
            if text in options or text == 'Не выбран':
                text += f' (запись {r[0]})'
            options[text] = r[0]
        widget = Combo(parent, options)
        if selected is not None:
            widget.setCurrentIndex(widget.findData(selected))
        return form_field(parent, widget, title, col, row=row)

    def products(self):
        cats=self.store.catalogs(self.uid)
        top=self.toolbar()
        place(label(top,'Поиск по артикулу или модели'), anchor='w')
        searchline = add_panel(top, fill='x',pady=(6,8))
        keyword = search_field(searchline)
        filterbar = add_panel(self.content, fill='x',pady=(0,12))
        selected = []
        for col, (key, title) in enumerate([('categories', 'Категория'), ('brands', 'Бренд'), ('sizes', 'Размер'), ('colors', 'Цвет')]):
            selected.append(choice_field(filterbar, title, 0, col, ['Все'] + [r[1] for r in cats[key]]))
        if self.admin:
            actions=self.toolbar()
            self.safe_actions(actions, [('Добавить',self.product_add),('Изменить модель',self.product_edit),
                ('Изменить вариант',lambda:self.product_edit('variant')),('Изменить цены',lambda:self.product_edit('price')),
                ('Удалить вариант',self.product_delete),('Удалить модель',lambda:self.product_delete(True))])
        cols=[('sku','Артикул',125),('model','Модель',185),('category','Категория',120),
              ('brand','Бренд',120),('size','Размер',80),('color','Цвет',110)]
        if self.admin: cols.append(('purchase','Закупочная цена',135))
        cols += [('price','Цена продажи',125),('stock','Остаток',100),('reserved','Резерв',90),('available','Доступно',105)]
        table=add_table(self.content,cols)
        def refresh():
            query=keyword.text().strip().casefold()
            filters = [control.currentText() for control in selected]
            rows=[r for r in self.store.products(self.uid) if matches(query,r,(2,3)) and
                  all(v=='Все' or v==actual for v,actual in zip(filters,r[4:8]))]
            table.set_rows(rows,lambda r:r[2:] if self.admin else r[2:8]+r[9:])
            info.setText(f'Найдено вариантов: {len(rows)}')
        search_controls(searchline,keyword,lambda:self.safe(refresh),selected)
        info = place(label(self.content, style='muted'), anchor='w', pady=(9,0))
        self.current_products=table
        self.safe(refresh)

    def product_add(self, model_id=None, variant_id=None, focus=None):
        catalogs = self.store.catalogs(self.uid)
        models = self.store.models(self.uid)
        selected_model = next((m for m in models if m[0] == model_id), None)
        if model_id and selected_model is None:
            raise ValueError('Выбранная модель не найдена')
        win, form = self.dialog('Карточка товара' if model_id else 'Новый товар', 1100, 890)
        bottom = add_panel(form, side='bottom',fill='x')
        place(label(form, 'Данные модели', 12, True), anchor='w', pady=(0, 10))
        block = add_panel(form, fill='x')
        name = text_field(block, 'Модель', 0, 0, selected_model[1] if selected_model else '')
        category = self.record_field(block, 'Категория', catalogs['categories'], 0, 1,
                                     selected=selected_model[4] if selected_model else None)
        brand = self.record_field(block, 'Бренд', catalogs['brands'], 0, 2, empty=True,
                                  selected=selected_model[5] if selected_model else None)
        place(label(form, 'Варианты товара', 12, True), anchor='w', pady=(8, 10))
        lines = []
        if model_id:
            sizes = {name: pk for pk, name in catalogs['sizes']}
            colors = {name: pk for pk, name in catalogs['colors']}
            lines = [dict(variant_id=r[0], sku=r[2], size_id=sizes[r[6]], color_id=colors[r[7]],
                          size_name=r[6], color_name=r[7], purchase_price=r[8], price=r[9])
                     for r in self.store.products(self.uid) if r[1] == model_id]
        original_ids = {r['variant_id'] for r in lines if r.get('variant_id')}
        variant_table = add_table(form, [('sku', 'Артикул', 185), ('size', 'Размер', 140),
                     ('color', 'Цвет', 150), ('purchase', 'Закупочная цена', 165),
                     ('price', 'Цена продажи', 165)], rows=7)
        def draw(keep_selection=False):
            variant_table.set_rows(lines, lambda r: (r['sku'], r['size_name'], r['color_name'],
                                   r['purchase_price'], r['price']), keep_selection=keep_selection)
        editor = add_panel(bottom, fill='x', pady=(12, 2))
        sku = text_field(editor, 'Артикул', 0, 0)
        size = self.record_field(editor, 'Размер', catalogs['sizes'], 0, 1)
        color = self.record_field(editor, 'Цвет', catalogs['colors'], 0, 2)
        purchase = text_field(editor, 'Закупочная цена, ₽', 1, 0, '0.00')
        retail = text_field(editor, 'Цена продажи, ₽', 1, 1, '0.00')
        def values(current=None):
            v = dict(sku=sku.text().strip(),size_id=size.currentData(),color_id=color.currentData(),
                     purchase_price=money(purchase.text()),price=money(retail.text()),
                     size_name=size.currentText(),color_name=color.currentText())
            if not all((v['sku'],v['size_id'],v['color_id'])):
                raise ValueError('Заполните артикул, размер и цвет')
            for row in lines:
                if row is current:
                    continue
                if row['sku'] == v['sku']:
                    raise ValueError('В списке уже есть этот артикул')
                if (row['size_id'], row['color_id']) == (v['size_id'], v['color_id']):
                    raise ValueError('В модели уже есть вариант с таким размером и цветом')
            return v
        def add_line():
            lines.append(values())
            draw()
            fill_text((sku, purchase, retail), ('', '0.00', '0.00'))
            sku.setFocus()
        def pick_line():
            if variant_table.selected_index() is None:
                return
            r = variant_table.chosen()
            fill_text((sku, purchase, retail), (r['sku'], r['purchase_price'], r['price']))
            size.setCurrentIndex(size.findData(r['size_id']))
            color.setCurrentIndex(color.findData(r['color_id']))
        def remove_line():
            row = variant_table.chosen()
            if message('Удаление варианта', f"Убрать вариант {row['sku']} из карточки?\n"
                                      'Если он участвовал в операциях, сохранить изменение не получится.', parent=win, question=True):
                lines.remove(row)
                draw()
        variant_table.on_selection(pick_line)
        controls = add_panel(bottom, fill='x', pady=(8, 0))
        self.safe_actions(controls, [('Добавить вариант',add_line),('Изменить выбранный вариант',lambda: edit_draft(variant_table, lines, values, lambda: draw(True), True)),
                                    ('Удалить выбранный вариант',remove_line)],win)
        def save():
            if not lines:
                raise ValueError('В карточке должен быть хотя бы один вариант товара')
            if variant_table.selected_index() is not None:
                selected = variant_table.chosen()
                selected.update(values(selected))
            self.store.save_product_card(self.uid, model_id,
                  {'name': name.text(), 'category_id': category.currentData(),
                   'brand_id': brand.currentData()}, lines,
                   original_ids - {r['variant_id'] for r in lines if r.get('variant_id')})
            self.finish(win, 'Товары')
        self.field_buttons(bottom,save,win.reject,win)
        draw()
        for index, line in enumerate(lines):
            if variant_id is not None and line.get('variant_id') == variant_id:
                variant_table.selectRow(index)
                variant_table.scrollTo(variant_table.model().index(index, 0))
                break
        if focus:
            (purchase if focus == 'price' else sku).setFocus()

    def product_edit(self, mode=None):
        row = self.current_products.chosen()
        self.product_add(row[1], row[0] if mode else None, mode)

    def product_delete(self, whole_model=False):
        row = self.current_products.chosen()
        title = 'Удалить модель целиком' if whole_model else 'Удалить вариант'
        desc = (f'Удалить модель «{row[3]}» со всеми вариантами?' if whole_model
                else f'Удалить вариант с артикулом {row[2]}?')
        if message(title, desc + '\n\nЕсли товар участвовал в операциях, '
                               'удаление будет запрещено.', parent=self.root, question=True):
            self.store.delete_product(self.uid, row[1], None if whole_model else row[0])
            self.show('Товары')

    def customers(self):
        rows=self.store.customers(self.uid)
        place(label(self.content,'Поиск по ФИО, телефону или почте'), anchor='w',pady=(0,4))
        bar=self.toolbar()
        query = search_field(bar, (0, 10))
        actions=self.toolbar()
        cols=[('name','ФИО',245),('phone','Телефон',150),('email','Почта',220),
              ('purchases','Покупок',100),('balance','Бонусы',120)]
        search_controls(bar,query,lambda:self.safe(refresh))
        self.safe_actions(actions, [('Добавить',self.customer_dialog),('Изменить',lambda:self.customer_dialog(table.chosen())),
            ('История покупок',self.customer_detail),('Бонусные операции',lambda:self.customer_detail(True))])
        table=add_table(self.content,cols)
        def refresh():
            text=query.text().strip().casefold()
            visible = [r for r in rows if text in ' '.join(r[1:4]).casefold()]
            table.set_rows(visible,lambda r:(r[1],r[2],r[3],r[5],r[4]))
        self.customer_selection=table
        refresh()

    def customer_dialog(self,row=None):
        win,frame=self.dialog('Покупатель',690,510)
        form = add_panel(frame, fill='x')
        values = row[1:4] if row else ('', '', '')
        name, phone, email = text_fields(form, zip(('ФИО', 'Телефон', 'Электронная почта'), values))
        place(label(frame,'Бонусный баланс',12,True), anchor='w',pady=(4,5))
        place(entry(frame,fmt(row[4]) if row else '0.00',readonly=True), anchor='w')
        def save():
            self.store.customer_save(self.uid,row[0] if row else None,name.text(),phone.text(),email.text())
            self.finish(win, 'Покупатели')
        self.field_buttons(frame,save,win.reject,win)

    def customer_detail(self,bonuses=False):
        row=self.customer_selection.chosen()
        history,operations=self.store.customer_history(self.uid,row[0])
        if bonuses:
            columns = [('date','Дата',180),('amount','Бонусы',115),('desc','Операция',480)]
        else:
            columns = [('sale','Продажа №',115),('date','Дата',180),('amount','Оплачено',150),
                       ('used','Списано бонусов',155),('earned','Начислено',150)]
        self.history_table(row[1]+(' – бонусы' if bonuses else ' – покупки'),
                           operations if bonuses else history, columns, 850, 600)

    def variant_choices(self, catalog):
        return {self.variant_title(row): row[0] for row in catalog}

    @staticmethod
    def variant_title(row):
        return f'{row[2]} · {row[3]} · {row[6]}/{row[7]} · {row[9]:.2f} ₽ · доступно {row[12]}'

    def stock_problem(self, row, count):
        if count > row[12]:
            return self.variant_title(row), count, row[10], row[11], row[12]

    def cart_dialog(self,kind,reserve=None,embedded=False):
        supply = kind == 'Поставка'
        if supply and not self.admin:
            raise PermissionError('Поставки доступны администратору')
        catalog=self.store.products(self.uid)
        by_id={r[0]: r for r in catalog}
        win, frame = (self.root, self.content) if embedded else self.dialog('Оформление: ' + kind, 1100, 820)
        footer = add_panel(frame, side='bottom',fill='x',pady=(7,0))
        extras = add_panel(frame, fill='x',pady=(0,8))
        if supply:
            supplier_field=self.record_field(extras,'Поставщик',self.store.catalogs(self.uid)['suppliers'],0,0)
            date_field=text_field(extras,'Дата (ДД.ММ.ГГГГ)',0,1,fmt(date.today()))
        else:
            customers=self.store.customers(self.uid)
            customer_by_id={r[0]:r for r in customers}
            chosen_customer=self.record_field(extras,'Покупатель (необязательно)' if not reserve else 'Покупатель',customers,0,0,
                                             empty=True,
                                             selected=reserve['customer_id'] if reserve else None)
            text_field(extras,'Дата оформления',0,1,fmt(date.today()),readonly=True)
            loyalty=self.store.loyalty(self.uid)
            bonus_frame = panel(footer)
            place(label(bonus_frame,'Бонусы и оплата',12,True), anchor='w',pady=(0,3))
            bonus_fields = add_panel(bonus_frame, fill='x')
            order_discount, balance_field, bonus_entry, earned_field = text_fields(bonus_fields, [
                ('Общая скидка, %', '0'), ('Баланс бонусов', '0.00'),
                ('Списать бонусов, ₽', '0'), ('Начисление бонусов', '0.00')], 4)
            for field in (balance_field, earned_field):
                field.setReadOnly(True)
            bonus_hint = label(bonus_frame, text='', style='muted', wrap=True)
            place(bonus_hint, fill='x',pady=(3,0))
        text_field(extras,'Сотрудник',0,2,self.user['name'],readonly=True)
        if reserve:
            chosen_customer.setEnabled(False)
            place(label(frame,'Продажа из резерва: состав покупки фиксирован',10,True), anchor='w',pady=(0,8))
        pick = add_panel(frame, fill='x',pady=(0,10))
        product_field = choice_field(pick, 'Товар / вариант', 0, 0, self.variant_choices(catalog), weight=6)
        quantity_field = text_field(pick, 'Количество', 0, 1, '1', width=105)
        price = fmt(catalog[0][8]) if supply and catalog else '' if supply else '0'
        price_field = text_field(pick, 'Закупочная цена' if supply else 'Скидка на позицию, %',
                            0, 2, price, weight=2, width=145 if supply else 160)
        if supply:
            def fill_purchase_price():
                item = by_id.get(product_field.currentData())
                price_field.setText(fmt(item[8]) if item else '')
            product_field.activated.connect(lambda *_: fill_purchase_price())
        basket=[]
        foot = add_panel(frame, fill='x', pady=(0,10))
        cols = [('sku', 'Артикул', 150 if supply else 130), ('name', 'Товар / вариант', 310 if supply else 270),
                ('qty', 'Количество', 110), ('price', 'Закупочная цена, ₽' if supply else 'Цена, ₽', 175 if supply else 125)]
        if not supply:
            cols.append(('disc', 'Скидка, %', 115))
        cols.append(('amount', 'Сумма, ₽', 140 if supply else 130))
        table=add_table(frame,cols,rows=5)
        total=Decimal('0')
        def redraw():
            nonlocal total
            total=Decimal('0')
            def display(line):
                nonlocal total
                item=by_id[line['variant_id']]
                count=line['quantity']
                price=line['purchase_price'] if supply else item[9]
                cost=price*count if supply else line_amount(price, count, line['discount'])
                total+=cost
                row=(item[2],f'{item[3]} · {item[6]}/{item[7]}',count,price)
                return row+(cost,) if supply else row+(line['discount'],cost)
            table.set_rows(basket,display)
            update_total()
        def update_total():
            if supply:
                total_field.setText(fmt(total))
                return
            customer = customer_by_id.get(chosen_customer.currentData())
            balance = customer[4] if customer else Decimal('0.00')
            balance_field.setText(fmt(balance))
            bonus_entry.setEnabled(bool(customer))
            if not customer:
                bonus_entry.setText('0')
            total_field.clear()
            try:
                discount = percent(order_discount.text())
                spent = money(bonus_entry.text())
                deduction, paid, earned, available = sale_totals(total, discount, spent, balance, *loyalty, bool(customer))
                total_field.setText(fmt(total - deduction))
                fill_text((paid_field, earned_field), (paid, earned))
                bonus_hint.setText((f'Начисление: {fmt(loyalty[0])}% · Можно списать: {available:.2f} ₽'
                    if customer else 'Бонусы доступны только при выбранном покупателе.'))
            except ValueError as error:
                fill_text((paid_field, earned_field), ('', ''))
                bonus_hint.setText(str(error))
        def line_values(current=None):
            if reserve:
                raise ValueError('Состав резерва нельзя изменить')
            variant_id=product_field.currentData()
            if variant_id not in by_id:
                raise ValueError('Выберите товар')
            if any(r is not current and r['variant_id']==variant_id for r in basket):
                raise ValueError('Товар уже добавлен. Выберите его и нажмите «Изменить позицию».')
            count=quantity(quantity_field.text())
            item=by_id[variant_id]
            problem = self.stock_problem(item, count) if not supply else None
            if problem:
                raise StockError([problem])
            return {'variant_id':variant_id,'quantity':count,
                    'purchase_price' if supply else 'discount':(money if supply else percent)(price_field.text())}
        def use_selected():
            if table.selected_index() is None or reserve:
                return
            line=table.chosen()
            product_field.setCurrentIndex(product_field.findData(line['variant_id']))
            fill_text((quantity_field, price_field), (line['quantity'], line['purchase_price'] if supply else line['discount']))
        self.safe_actions(foot, [
            ('Добавить позицию', lambda: edit_draft(table, basket, line_values, redraw)),
            ('Изменить позицию', lambda: edit_draft(table, basket, line_values, redraw, True)),
            ('Удалить позицию', lambda: remove_selected(table, basket, redraw))], win, enabled=not reserve)
        table.on_selection(use_selected)
        if not supply:
            place(bonus_frame, fill='x',pady=(3,3))
        totals = add_panel(footer,fill='x',pady=(3,3))
        total_field = text_field(totals,'Итог поставки, ₽' if supply else 'Итог продажи, ₽',0,0,'0.00',readonly=True)
        if not supply:
            paid_field = text_field(totals,'К оплате, ₽',0,1,'0.00',readonly=True)
        set_column(totals, 2,weight=2)
        def save():
            if supply:
                d=parse_date(date_field.text())
                result=self.store.save_supply(self.uid,supplier_field.currentData(),basket,d)
                message('Поставка',f'Поставка №{result} сохранена',parent=win)
                section='Поставки'
            else:
                if not reserve:
                    latest = {r[0]: r for r in self.store.products(self.uid)}
                    if any(line['variant_id'] not in latest for line in basket):
                        raise ValueError('Товар больше не существует. Обновите продажу.')
                    errors = [self.stock_problem(latest[line['variant_id']], line['quantity']) for line in basket]
                    if any(errors):
                        raise StockError([error for error in errors if error])
                if not basket:
                    raise ValueError('Добавьте хотя бы один товар')
                update_total()
                if not paid_field.text():
                    raise ValueError(bonus_hint.text())
                expected = (money(paid_field.text()), money(earned_field.text()))
                sale_lines = [dict(line, expected_price=by_id[line['variant_id']][9]) for line in basket]
                result,paid,earned=self.store.save_sale(self.uid,chosen_customer.currentData(),
                    sale_lines,order_discount.text(),bonus_entry.text(),
                    reserve['reservation_id'] if reserve else None, expected)
                message('Продажа',f'Продажа №{result} сохранена\n'
                                    f'Оплачено: {paid:.2f} ₽\nНачислено бонусов: {earned:.2f}',parent=win)
                section='Продажи'
            self.finish(win, section)
        if reserve:
            if any(row[0] not in by_id for row in reserve['items']):
                raise ValueError('Состав резерва изменился. Откройте резерв повторно.')
            for control in (product_field, quantity_field, price_field):
                control.setEnabled(False)
            basket.extend({'variant_id':r[0],'quantity':r[2],
                           'discount':Decimal('0')} for r in reserve['items'])
        close = (lambda: self.show(self.page_name)) if embedded else win.reject
        self.field_buttons(footer, save, close, win, 'Сохранить' if supply else 'Оформить', 9)
        if not supply:
            for signal in (chosen_customer.activated, order_discount.textEdited, bonus_entry.textEdited):
                signal.connect(lambda *_: update_total())
        redraw()

    def transaction_page(self, kind, history):
        self.history_button('История продаж' if kind == 'Продажа' else 'История поставок', history)
        self.cart_dialog(kind, embedded=True)

    def history_button(self, title, history):
        bar = self.toolbar()
        place(self.action_button(bar, title, history), side='left')

    def sales_history(self):
        sales = self.store.sale_list(self.uid)
        win, frame = self.dialog('История продаж', 1190, 710)
        bar = add_panel(frame, fill='x', pady=(0, 12))
        place(self.action_button(bar, 'Посмотреть состав продажи', self.sale_detail, win), side='left')
        table = add_table(frame, [('id', '№', 85), ('date', 'Дата и время', 190),
            ('customer', 'Покупатель', 245), ('seller', 'Продавец', 210),
            ('paid', 'Оплачено, ₽', 130), ('used', 'Списано бонусов', 150),
            ('earned', 'Начислено', 135)], records=sales)
        self.sales_selection = table
        table.doubleClicked.connect(lambda *_: self.safe(self.sale_detail, win))

    def sale_detail(self):
        sale=self.sales_selection.chosen()
        items=self.store.sale_items(self.uid,sale[0])
        win,frame=self.dialog(f'Продажа №{sale[0]}',1160,680)
        place(label(frame,f'Дата: {fmt(sale[1])}     Покупатель: {sale[2]}     Оплачено: {fmt(sale[4])} ₽',
              11,True), anchor='w',pady=(0,16))
        table=add_table(frame,[('sku','Артикул',110),('name','Модель',200),('size','Размер',80),
                             ('color','Цвет',95),('qty','Кол-во',75),('price','Цена',105),
                             ('disc','Скидка, %',115),('amount','Оплачено',115),('returned','Возвращено',110)])
        table.set_rows(items, lambda row: row[1:9] + (row[11],))

    def supplies_history(self):
        records = self.store.supply_list(self.uid)
        win, frame = self.dialog('История поставок', 1360, 790)
        bar = add_panel(frame, fill='x', pady=(0,9))
        place(label(bar, 'История поставок', 19, True), side='left')
        place(button(bar, 'Закрыть', win.reject), side='right')
        place(label(frame,text=f'Поставок: {len(records)} · Выберите поставку для просмотра состава',
                  style='muted'), anchor='w',pady=(0,10))
        body = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical, frame)
        body.setChildrenCollapsible(False)
        place(body, fill='both',expand=True)
        top=panel(body)
        bottom=panel(body)
        body.addWidget(top)
        body.addWidget(bottom)
        table=add_table(top,[('id','№',60),('date','Дата поступления',170),
            ('supplier','Поставщик',210),('employee','Сотрудник',240),
            ('positions','Позиций',100),('amount','Сумма, ₽',125)], rows=5, records=records)
        detail_bar = add_panel(bottom, fill='x',pady=(8,7))
        detail_title = place(label(detail_bar, 'Состав поставки', 12, True), side='left')
        total = place(label(detail_bar, style='total', bold=True), side='right')
        details=add_table(bottom,[('sku','Артикул',150),('name','Модель',280),
            ('qty','Количество',115),('price','Закупочная цена, ₽',180),('sum','Сумма, ₽',145)],rows=5)
        def show_items():
            if table.selected_index() is None:
                details.set_rows([])
                detail_title.setText('Состав поставки')
                total.setText('')
                return
            row=table.chosen()
            items=self.store.query('''SELECT v.sku,p.name,i.quantity,i.purchase_price,i.quantity*i.purchase_price
                FROM supply_items i JOIN product_variants v ON v.variant_id=i.variant_id
                JOIN products p ON p.product_id=v.product_id WHERE i.supply_id=%s
                ORDER BY i.supply_item_id''',(row[0],),self.uid,True)
            details.set_rows(items)
            detail_title.setText(f'Состав поставки №{row[0]}')
            total.setText(f'Итого: {fmt(row[5])} ₽')
        table.on_selection(lambda: self.safe(show_items,win))
        if records:
            table.selectRow(0)

    def reservations(self):
        records = self.store.reserve_list(self.uid)
        customers = self.store.customers(self.uid)
        variants = self.store.products(self.uid)
        view = add_panel(self.content, fill='both', expand=True)
        compact = self.root.width() < 1500
        left, right = self.panels(view, 420 if compact else 540, 370 if compact else 480, 13)
        place(label(left, 'Список резервов', 12, True), anchor='w', pady=(0, 9))
        searchbar = add_panel(left, fill='x', pady=(0, 9))
        query = search_field(searchbar, (0, 7))
        status = Combo(searchbar, ['Все', 'Действует', 'Истёк', 'Продан', 'Отменён'])
        place(status, side='left')
        buttons = add_panel(left, fill='x', pady=(0, 10))
        tb = add_table(left, [('customer', 'Покупатель', 185), ('expires', 'Срок', 158),
                    ('items', 'Состав', 290), ('qty', 'Количество', 98),
                    ('status', 'Статус', 110)], rows=14)
        statuses = {'active': 'Действует', 'expired': 'Истёк',
                    'completed': 'Продан', 'cancelled': 'Отменён'}
        def refresh():
            text = query.text().strip().casefold()
            visible = [r for r in records if matches(text,r,(0,1,5)) and
                       status.currentText() in ('Все',statuses.get(r[4],r[4]))]
            tb.set_rows(visible,lambda r:(r[1],r[3],r[5],
                r[6],
                statuses.get(r[4],r[4])))
        reserve_actions = [('Найти', refresh), ('Сбросить', lambda: reset_search(query, refresh, (status,))),
                           ('Отменить резерв', self.cancel_reservation), ('Продать', self.sell_reservation)]
        for i, (title, action) in enumerate(reserve_actions):
            row = 1 if compact and i >= 2 else 0
            col = (0 if i == 2 else 2) if row else i
            place_grid(self.action_button(buttons, title, action), row=row, column=col,
                       columnspan=2 if row and i == 2 else 1, sticky='w', padx=(0,5), pady=(4*row,0))
        status.activated.connect(lambda *_: self.safe(refresh))
        query.returnPressed.connect(lambda: self.safe(refresh))
        self.reserve_selection = tb
        refresh()

        place(label(right, 'Новый резерв', 12, True), anchor='w', pady=(0, 9))
        bar = add_panel(right, side='bottom', fill='x', pady=(2, 6))
        fields = add_panel(right, fill='x')
        customer = self.record_field(fields, 'Покупатель', customers, 0, 0)
        deadline = text_field(fields, 'Срок (ДД.ММ.ГГГГ ЧЧ:ММ)', 1 if compact else 0, 0 if compact else 1,
                  (datetime.now() + timedelta(days=2)).strftime('%d.%m.%Y %H:%M'))
        variant_index = {r[0]: r for r in variants}
        lookup = add_panel(right, fill='x', pady=(12, 8))
        product = choice_field(lookup, 'Товар / артикул', 0, 0, self.variant_choices(variants),
                               weight=1 if compact else 5, span=2 if compact else 1)
        amount = text_field(lookup, 'Количество', int(compact), 0 if compact else 1,
                            '1', width=None if compact else 110)
        lines = []
        def redraw():
            selected.set_rows(lines, lambda r:(r['sku'],r['quantity']))
        def values():
            vid = product.currentData()
            if vid not in variant_index:
                raise ValueError('Выберите товар')
            q = quantity(amount.text())
            found = variant_index[vid]
            if q > found[12]:
                raise ValueError(f'Доступно только {found[12]} шт. товара {found[2]}')
            if any(r['variant_id'] == vid for r in lines):
                raise ValueError('Этот вариант уже добавлен')
            return {'variant_id':vid,'quantity':q,'sku':f'{found[2]} · {found[3]} · {found[6]}/{found[7]}'}
        def add():
            edit_draft(selected, lines, values, redraw)
        place_grid(self.action_button(lookup, 'Добавить позицию', add), row=3 if compact else 1,column=1 if compact else 2,sticky='ew')
        set_column(lookup, 1 if compact else 2,minsize=145)
        selected = add_table(right, [('sku', 'Товар / вариант', 250),
            ('quantity', 'Количество', 140)], rows=6, pady=(9, 9))
        remove = lambda: remove_selected(selected, lines, redraw)
        place_grid(self.action_button(bar, 'Удалить позицию', remove), row=0,column=0,sticky='w',padx=(0,5))
        def save():
            if not lines:
                raise ValueError('Добавьте хотя бы один товар')
            dt = parse_date(deadline.text(), with_time=True)
            rid = self.store.save_reservation(self.uid, customer.currentData(), dt, lines)
            message('Резерв', f'Резерв №{rid} сохранён', parent=self.root)
            self.show('Резервы')
        place_grid(self.action_button(bar, 'Сохранить резерв', save), row=1 if compact else 0,column=0 if compact else 2,sticky='w',pady=(4 if compact else 0,0))
        place_grid(button(bar,'Очистить',lambda:(lines.clear(),redraw())), row=1 if compact else 0,column=1,sticky='w',padx=(0,5),pady=(4 if compact else 0,0))

    def reserve_selected(self):
        row=self.reserve_selection.chosen()
        if row[4]!='active' or row[3] <= datetime.now():
            raise ValueError('Этот резерв уже не действует. Обновите список')
        data=self.store.query('SELECT customer_id FROM reservations WHERE reservation_id=%s',
                              (row[0],),self.uid)
        if not data:
            raise ValueError('Резерв не найден. Обновите список')
        return {'reservation_id':row[0],'customer_id':data[0][0],
                'items':self.store.reservation_items(self.uid,row[0]),
                'customer_name':row[1],'expires_at':row[3]}

    def sell_reservation(self):
        self.cart_dialog('Продажа',self.reserve_selected())

    def cancel_reservation(self):
        reserve=self.reserve_selected()
        win,frame=self.dialog('Отмена резерва',900,600)
        fields=add_panel(frame,fill='x')
        text_fields(fields, [('Покупатель', reserve['customer_name']), ('Срок', fmt(reserve['expires_at']))], 2, True)
        place(label(frame,'Состав резерва',12,True), anchor='w',pady=(5,8))
        table=add_table(frame,[('sku','Артикул',180),('name','Товар / вариант',420),('qty','Количество',120)])
        variants={r[0]:r for r in self.store.products(self.uid)}
        table.set_rows([(sku,f'{variants[vid][3]} · {variants[vid][6]}/{variants[vid][7]}',qty) for vid,sku,qty in reserve['items']])
        place(label(frame,'Отменить выбранный резерв?',12,True), anchor='w',pady=(8,4))
        place(label(frame,text='Зарезервированные товары снова станут доступны для продажи.',wrap=True), fill='x')
        def confirm():
            self.store.cancel_reservation(self.uid,reserve['reservation_id'])
            self.finish(win, 'Резервы')
        bar=add_panel(frame,fill='x',pady=(9,0))
        place(button(bar,'Да',lambda:self.safe(confirm,win),style='danger'), side='left',padx=(0,8))
        place(button(bar,'Нет',win.reject), side='left')

    def returns(self):
        self.history_button('История возвратов', self.returns_history)
        self.return_dialog()

    def returns_history(self):
        rows = self.store.returns_list(self.uid)
        self.history_table('История возвратов', rows, [('id','№ возврата',110),('date','Дата',175),
            ('sale','Продажа №',120),('employee','Сотрудник',215),
            ('amount','Выплачено, ₽',160),('reason','Причина',330)],1090,660)

    def return_dialog(self):
        sales=self.store.sale_list(self.uid)
        win,frame=self.root,self.content
        if not sales:
            place(label(frame,'Пока нет продаж. Оформите продажу, чтобы сделать возврат.'), anchor='w')
            return
        footer = add_panel(frame, side='bottom',fill='x',pady=(5,0))
        top = add_panel(frame, fill='x',pady=(0,13))
        sale_labels={f'Продажа №{r[0]} · {fmt(r[1])} · {r[2]} · {fmt(r[4])} ₽':r[0] for r in sales}
        sale_field = choice_field(top, 'Исходная продажа', 0, 0, sale_labels, weight=5)
        search_sale = text_field(top, 'Номер продажи / покупатель', 0, 1, weight=2)
        def filter_sales(event=None):
            term=search_sale.text().strip().casefold()
            current = sale_field.currentData()
            sale_field.set_choices({text: pk for text, pk in sale_labels.items() if term in text.casefold()})
            if sale_field.findData(current) >= 0:
                sale_field.setCurrentIndex(sale_field.findData(current))
        search_sale.textEdited.connect(filter_sales)
        place_grid(button(top,'Найти',filter_sales), row=1,column=2,sticky='ew',padx=(0,8))
        place_grid(self.action_button(top, 'Показать товары', lambda: load(), win), row=1,column=3,sticky='ew')
        place(label(frame,'Выберите товар и укажите количество к возврату. Выплата рассчитывается по оплаченной цене.'), anchor='w',pady=(0,7))
        source=add_table(frame,[('item','Товар / вариант',280),('sold','Купленное количество',170),
            ('returned','Уже возвращено',155),('qty','Количество к возврату',170),
            ('price','Оплаченная цена, ₽',155),('amount','Выплата, ₽',135)],rows=5)
        edit=add_panel(footer,fill='x',pady=(0,8))
        quantity_field = text_field(edit, 'Количество к возврату', 0, 0, '1', weight=0, width=180)
        restock_box=place_grid(checkbox(edit, 'Вернуть товар в остаток', True), row=1,column=1,sticky='w',padx=(0,8))
        lines={}
        selected_items=[]
        loaded_sale=None
        def load():
            nonlocal selected_items,loaded_sale
            sale_id=sale_field.currentData()
            if not sale_id:raise ValueError('Продажа не найдена. Уточните номер или покупателя')
            selected_items=self.store.sale_items(self.uid,sale_id)
            lines.clear()
            loaded_sale=sale_id
            source.clearSelection()
            redraw()
        def check_sale():
            if sale_field.currentData()!=loaded_sale:
                raise ValueError('Нажмите «Показать товары» для выбранной продажи')
        def add():
            check_sale()
            row=source.chosen()
            count=quantity(quantity_field.text())
            if count>row[5]-row[11]:
                raise ValueError(f'Можно вернуть только {row[5]-row[11]} шт.')
            lines[row[0]]={'sale_item_id':row[0],'quantity':count,'restock':restock_box.isChecked()}
            redraw()
        def remove():
            check_sale()
            row=source.chosen()
            if row[0] not in lines:
                raise ValueError('Для выбранного товара не указано количество к возврату')
            del lines[row[0]]
            redraw()
        def select():
            if source.selected_index() is not None:
                line = lines.get(source.chosen()[0], {'quantity': 1, 'restock': True})
                quantity_field.setText(str(line['quantity']))
                restock_box.setChecked(line['restock'])
        source.on_selection(select)
        place_grid(self.action_button(edit, 'Добавить в возврат', add, win), row=1,column=2,sticky='w',padx=(0,8))
        place_grid(self.action_button(edit, 'Удалить позицию', remove, win), row=1,column=3,sticky='w')
        set_column(edit, 4,weight=1)
        place(label(footer,'Расчёт бонусов и выплаты',12,True), anchor='w',pady=(0,6))
        totals=add_panel(footer,fill='x',pady=(0,8))
        fields = text_fields(totals, [(title, '0.00') for title in
            ('Восстановленные бонусы', 'Отменённые бонусы', 'Итог выплаты, ₽')], 3, True)
        def redraw():
            restored=cancelled=refund=Decimal('0.00')
            def display(row):
                nonlocal restored,cancelled,refund
                count=lines.get(row[0],{}).get('quantity',0)
                previous,total=Decimal(row[11]),Decimal(row[5])
                payout, used, earned = [return_share(value, previous, count, total) for value in row[8:11]]
                restored += used
                cancelled += earned
                refund+=payout
                return (f'{row[1]} · {row[2]} · {row[3]}/{row[4]}',row[5],row[11],count,cents(row[8]/total),payout)
            source.set_rows(selected_items, display, keep_selection=True)
            fill_text(fields, (restored, cancelled, refund))
        reason_row = add_panel(footer, fill='x',pady=(4,5))
        place(label(reason_row,'Причина возврата (необязательно)'), side='left',padx=(0,10))
        reason=entry(reason_row)
        place(reason, side='left',fill='x',expand=True)
        def save():
            sale=sale_field.currentData()
            check_sale()
            restored, reversed_bonus, refund = [money(field.text()) for field in fields]
            return_id,refund,restored,reversed_bonus=self.store.save_return(self.uid,sale,list(lines.values()),reason.text(),
                (refund, restored, reversed_bonus))
            message('Возврат',f'Возврат №{return_id} оформлен\nВыплата: {refund:.2f} ₽\n'
                                f'Восстановлено бонусов: {restored:.2f}\n'
                                f'Отменено начислений: {reversed_bonus:.2f}',parent=win)
            self.show('Возвраты')
        self.field_buttons(footer, save, lambda: self.show('Возвраты'), win, margin=9)
        load()

    def settings(self):
        tabs = add_panel(self.content, fill='x',pady=(0,14))
        area = add_panel(self.content, fill='both',expand=True)
        def select_tab(active):
            clear(area)
            for tab in (refs_button, loyalty_button):
                set_role(tab, 'primary' if tab is active else '')
        def loyalty():
            select_tab(loyalty_button)
            a,m=self.store.loyalty(self.uid)
            box = add_panel(area, anchor='w',fill='x')
            a_entry, m_entry = text_fields(box, [('Процент начисления бонусов, %', fmt(a)),
                ('Максимальный процент оплаты бонусами, %', fmt(m))])
            place(label(area,text='Новые значения применяются к следующим продажам, предыдущие операции не пересчитываются.',wrap=True), fill='x',pady=(7,20))
            def save():
                self.store.set_loyalty(self.uid,a_entry.text(),m_entry.text())
                message('Настройки','Параметры программы лояльности сохранены')
            place(self.action_button(area, 'Сохранить', save), anchor='w')
        titles={'categories':'Категории','brands':'Бренды','sizes':'Размеры','colors':'Цвета','suppliers':'Поставщики'}
        def references():
            select_tab(refs_button)
            buttons = add_panel(area, fill='x',pady=(0,12))
            inner = add_panel(area, fill='both',expand=True)
            for key,title in titles.items():
                place(button(buttons,title,lambda k=key:self.safe(lambda:ref_inner(inner,k))), side='left',padx=(0,8))
            ref_inner(inner,'categories')
        def ref_inner(parent,table):
            clear(parent)
            rows = self.store.query(
                "SELECT supplier_id,name,COALESCE(phone,''),COALESCE(email,'') FROM suppliers ORDER BY name",
                user_id=self.uid, admin=True) if table == 'suppliers' else self.store.catalogs(self.uid, table)[table]
            listing, editor = self.panels(parent, 380, 285, 14, editor_padding=True)
            place(label(listing,titles[table],13,True), anchor='w',pady=(0,9))
            place(label(listing,'Поиск по названию'), anchor='w',pady=(0,4))
            bar = add_panel(listing, fill='x',pady=(0,9))
            search = search_field(bar, (0, 7))
            controls = add_panel(listing, fill='x',pady=(0,9))
            tb=add_table(listing,[('name','Название',400)])
            editing=None
            heading=place(label(editor, 'Новая запись', 13, True), anchor='w',pady=(0,12))
            form = add_panel(editor, fill='x')
            names = ['Название', 'Телефон', 'Почта'] if table == 'suppliers' else ['Название']
            fields = text_fields(form, [(title, '') for title in names])
            name = fields[0]
            def load_form(row=None):
                nonlocal editing
                editing = row[0] if row else None
                heading.setText('Изменение записи' if row else 'Новая запись')
                fill_text(fields, row[1:] if row else [''] * len(fields))
                name.setFocus()
            def display():
                visible=[r for r in rows if search.text().casefold() in r[1].casefold()]
                tb.set_rows(visible,lambda r:(r[1],))
            def save():
                phone, email = [field.text() for field in fields[1:]] if len(fields) == 3 else (None, None)
                self.store.catalog_save(self.uid, table, name.text(), editing, phone, email)
                ref_inner(parent,table)
            def delete_record():
                row=tb.chosen()
                if not message('Удалить запись',f'Удалить «{row[1]}» из справочника?\nЕсли запись используется в товарах или операциях, удаление будет запрещено.',parent=self.root, question=True):return
                self.store.catalog_delete(self.uid,table,row[0])
                ref_inner(parent,table)
            search_controls(bar,search,lambda:self.safe(display))
            self.safe_actions(controls,[('Добавить',load_form),('Изменить',lambda:load_form(tb.chosen())),('Удалить',delete_record)])
            self.field_buttons(editor,save,load_form)
            place(label(editor,text='Записи, используемые в товарах или операциях, удалить нельзя.',style='muted',wrap=True), fill='x',pady=(12,0))
            tb.doubleClicked.connect(lambda *_: self.safe(lambda:load_form(tb.chosen())))
            display()
        refs_button = place(self.action_button(tabs, 'Справочники', references), side='left')
        loyalty_button = place(self.action_button(tabs, 'Программа лояльности', loyalty), side='left', padx=8)
        references()

    def reports(self):
        period = add_panel(self.content, fill='x', pady=(0, 14))
        start = text_field(period, 'Начало периода', 0, 0, fmt(date.today().replace(day=1)), width=190)
        end = text_field(period, 'Окончание периода', 0, 1, fmt(date.today()), width=190)
        place(label(self.content, 'Виды отчётов', 12, True), anchor='w', pady=(2, 9))
        checks = add_panel(self.content, fill='x', pady=(0, 13))
        selected = {}
        for kind in ('Продажи', 'Возвраты', 'Выручка', 'Остатки', 'Востребованность'):
            selected[kind] = place(checkbox(checks, kind, kind == 'Остатки'), side='left', padx=(0, 16))
        actions = add_panel(self.content, fill='x', pady=(0, 12))
        place(label(self.content,'Результаты отчёта',12,True), anchor='w',pady=(0,8))
        summary = place(label(self.content, 'Выберите виды отчётов и нажмите «Сформировать»', style='muted'), side='bottom',anchor='w', pady=(10, 0))
        table = add_table(self.content, [('date', 'Период', 145), ('kind', 'Вид отчёта', 160),
            ('item', 'Товар / артикул', 380), ('qty', 'Количество', 125),
            ('money', 'Сумма, ₽', 160), ('stock', 'Остаток', 125),
            ('extra', 'Примечание', 350)], rows=16)
        def generate():
            begin = parse_date(start.text()).date()
            finish = parse_date(end.text()).date()
            if finish < begin:
                raise ValueError('Дата окончания раньше даты начала')
            kinds = [kind for kind, var in selected.items() if var.isChecked()]
            if not kinds:
                raise ValueError('Выберите хотя бы один вид отчёта')
            result = []
            period_text = f'{begin.strftime("%d.%m.%Y")} – {finish.strftime("%d.%m.%Y")}'
            revenue = Decimal('0.00')
            for kind in kinds:
                rows = self.store.report(self.uid, kind, begin, finish)
                for r in rows:
                    if kind == 'Продажи':
                        record = (r[0], kind, f'Продажа №{r[1]} · {r[2]}', '', r[3], '',
                                  f'Списано {fmt(r[4])}, начислено {fmt(r[5])} бонусов')
                    elif kind == 'Возвраты':
                        record = (r[0], kind, f'Возврат №{r[1]} (продажа №{r[2]})', '', r[3], '', '')
                    elif kind == 'Выручка':
                        revenue += r[3]
                        record = (r[0], kind, f'Операция №{r[2]}', '', r[3], '', r[1])
                    elif kind == 'Остатки':
                        record = (period_text, kind, f'{r[1]} · {r[0]} · {r[2]} / {r[3]}',
                                  r[6], '', r[4], f'В резерве: {r[5]} · Доступно: {r[6]}')
                    else:
                        record = (period_text, kind, f'{r[0]} · {r[1]} · {r[2]} / {r[3]}',
                                  r[4], r[5], '', 'Продажи за вычетом возвратов за период')
                    result.append(record)
            table.set_rows(result)
            summary.setText(f'Сформировано строк: {len(result)}. Период: {period_text}' + (f' · Выручка: {revenue:.2f} ₽' if 'Выручка' in kinds else ''))
        place(self.action_button(actions, 'Сформировать', generate), side='left')

    def save_account(self, row, password='', active=None):
        self.store.save_account(self.uid, row[0], row[1], row[5] or '', row[2], row[3],
                                password, row[4] if active is None else active, make_hash)

    def accounts(self):
        accounts=self.store.accounts(self.uid)
        top=self.toolbar()
        query = text_field(top, 'Поиск по ФИО или логину', 0, 0, weight=4)
        role_filter = choice_field(top, 'Роль', 0, 1, ['Все', 'Продавец', 'Администратор'])
        activity_filter = choice_field(top, 'Активность', 0, 2, ['Все', 'Активные', 'Заблокированные'])
        controls=self.toolbar()
        table=add_table(self.content,[('name','ФИО',250),('login','Логин',200),('role','Роль',160),
                                    ('active','Активна',110),('phone','Телефон',190)])
        def refresh():
            text=query.text().strip().casefold()
            visible=[r for r in accounts if text in (r[1]+' '+r[2]).casefold()
                     and (role_filter.currentText()=='Все' or r[3]==role_filter.currentText())
                     and (activity_filter.currentText()=='Все' or r[4]==(activity_filter.currentText()=='Активные'))]
            table.set_rows(visible,lambda r:r[1:6])
        def change_password():
            row=table.chosen()
            password=ask_password('Смена пароля', f'Новый пароль для {row[2]}:', self.root)
            if password is None:return
            self.save_account(row, password)
            message('Пароль','Пароль изменён')
        def toggle():
            row=table.chosen()
            new_active=not row[4]
            if row[0]==self.uid and not new_active:
                raise ValueError('Нельзя заблокировать собственную учётную запись')
            if not message('Доступ',('Разблокировать' if new_active else 'Заблокировать')+
                                       f' пользователя {row[2]}?',parent=self.root, question=True):return
            self.save_account(row, active=new_active)
            self.show('Учётные записи')
        place_grid(button(top,'Найти',refresh), row=1,column=3,sticky='ew')
        self.safe_actions(controls, [('Создать',self.account_dialog),('Изменить ФИО / роль',lambda:self.account_dialog(table.chosen())),
            ('Сменить пароль',change_password),('Блокировать / разблокировать',toggle)])
        for control in (role_filter, activity_filter):
            control.activated.connect(lambda *_: refresh())
        query.returnPressed.connect(refresh)
        refresh()

    def account_dialog(self,row=None):
        win,frame=self.dialog('Учетная запись',760,630)
        body = add_panel(frame, fill='x')
        values = (row[1], row[5] or '', row[2]) if row else ('', '', '')
        fullname, phone, login = text_fields(body, zip(('ФИО сотрудника', 'Телефон', 'Уникальный логин'), values), 2)
        assigned=choice_field(body,'Роль',1,1,['Продавец','Администратор'],row[3] if row else None)
        password, confirm = [form_field(body, entry(body, show='*'), title, col, row=2)
            for col, title in enumerate(('Новый пароль (при изменении необязательно)', 'Подтвердите пароль'))]
        enabled=place_grid(checkbox(body, 'Учётная запись активна', bool(row[4]) if row else True),
            row=6,column=0,columnspan=2,sticky='w',pady=(4,20))
        def save():
            if password.text()!=confirm.text():raise ValueError('Пароли не совпадают')
            if row and row[0]==self.uid and (not enabled.isChecked() or assigned.currentText()!='Администратор'):
                raise ValueError('Нельзя отключить или понизить собственную учётную запись')
            self.store.save_account(self.uid,row[0] if row else None,fullname.text(),phone.text(),
                                    login.text(),assigned.currentText(),password.text(),enabled.isChecked(),make_hash)
            self.finish(win, 'Учётные записи')
        self.field_buttons(frame,save,win.reject,win)


def bootstrap_admin(root,store):
    with store.connect() as conn:
        if conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]:
            return True
    created = False
    win = QtWidgets.QDialog(root)
    win.setWindowTitle('Создание первого администратора')
    win.setMinimumWidth(510)
    card = add_panel(win, padding=22, fill='both', expand=True)
    place(label(card,'Первоначальная настройка',15,True), anchor='w',pady=(0,11))
    place(label(card,'В базе нет учетных записей. Создайте администратора.'), anchor='w',pady=(0,15))
    controls=[]
    for index,title in enumerate(('ФИО','Логин','Пароль (от 6 символов)','Повторите пароль')):
        place(label(card,title),anchor='w',pady=(4,2))
        controls.append(place(entry(card,show='*' if index>=2 else None),fill='x'))
    name,login,password,repeated=controls
    def create():
        nonlocal created
        try:
            if not name.text().strip() or not login.text().strip():
                raise ValueError('Введите ФИО и логин')
            if password.text()!=repeated.text():
                raise ValueError('Пароли не совпадают')
            hashed=make_hash(password.text())
            with store.connect(admin=True) as conn:
                if conn.execute('SELECT 1 FROM users LIMIT 1').fetchone():
                    raise ValueError('Администратор уже создан')
                role=conn.execute("SELECT role_id FROM roles WHERE name='Администратор'").fetchone()
                if not role:
                    raise ValueError('В базе отсутствует роль администратора')
                eid=conn.execute('INSERT INTO employees(full_name) VALUES (%s) RETURNING employee_id',
                                 (name.text().strip(),)).fetchone()[0]
                conn.execute('INSERT INTO users(employee_id,role_id,login,password_hash,is_blocked) '
                             'VALUES (%s,%s,%s,%s,false)',
                             (eid,role[0],login.text().strip(),hashed))
            created = True
            win.reject()
        except (ValueError,psycopg.Error) as e:
            text = str(e) if isinstance(e, ValueError) else 'Не удалось создать администратора. Проверьте подключение и права в PostgreSQL.'
            message('Создание администратора', text, parent=win, error=True)
    place(button(card,'Создать администратора',create), anchor='w',pady=(15,0))
    win.exec()
    return created


def main():
    application = QtWidgets.QApplication(sys.argv)
    application.setQuitOnLastWindowClosed(False)
    root = QtWidgets.QWidget()
    setup_style()
    set_role(root, 'root')
    try:
        store = Store(os.environ.get('CLOTHES_DB_PASSWORD'))
        with store.connect() as conn:
            conn.execute('SELECT 1')
    except psycopg.Error:
        message('Подключение к PostgreSQL', 'Не удалось подключиться к clothes_store.\nПроверьте пароль clothes_app и запущенный PostgreSQL.', parent=root, error=True)
        return
    try:
        if not bootstrap_admin(root,store):
            return
    except psycopg.Error:
        message('Ошибка базы данных', 'Не удалось проверить учётные записи. Проверьте подключение и права.', parent=root, error=True)
        return
    application.setQuitOnLastWindowClosed(True)
    interface = App(root,store)
    def toggle_fullscreen():
        if root.isFullScreen():
            root.showMaximized()
        else:
            root.showFullScreen()

    fullscreen = QtGui.QShortcut(QtGui.QKeySequence('F11'), root)
    fullscreen.activated.connect(toggle_fullscreen)
    root.showFullScreen()
    sys.exit(application.exec())


if __name__=='__main__':
    main()