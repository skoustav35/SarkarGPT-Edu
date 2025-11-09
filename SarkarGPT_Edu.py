import sys, os, json, io, base64, threading, traceback, random
from datetime import datetime
from functools import partial

from PIL import Image, ImageQt

import requests
from deep_translator import GoogleTranslator

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_RIGHT, TA_CENTER, TA_JUSTIFY
    from reportlab.lib import colors
    from reportlab.lib.units import cm
except ImportError:
    print("Warning: ReportLab not found. PDF generation will be disabled.")
    SimpleDocTemplate = None

try:
    from openai import OpenAI
except Exception:
    OpenAI = None

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout,
    QStackedWidget, QListWidget, QListWidgetItem, QTextEdit, QLineEdit, QFileDialog, QMessageBox,
    QComboBox, QCheckBox, QSpinBox, QGroupBox, QFormLayout, QTabWidget, QSlider, QFrame,
    QSplitter, QInputDialog, QSizePolicy, QScrollArea, QRadioButton
)
from PyQt6.QtGui import QIcon, QPixmap, QFont, QColor, QPalette, QBrush
from PyQt6.QtCore import (
    Qt, QTimer, pyqtSignal, QObject, QSize, QEvent, QRect,
    QPropertyAnimation, QEasingCurve, QSequentialAnimationGroup, QPoint
)

# --- Application Data Setup ---
APP_DATA_DIR = "SarkarGPT_Data"
if not os.path.exists(APP_DATA_DIR):
    os.makedirs(APP_DATA_DIR)

API_KEY_FILE = os.path.join(APP_DATA_DIR, "api_keys.json")
PREF_FILE = os.path.join(APP_DATA_DIR, "preferences.json")
TEMPLATES_FILE = os.path.join(APP_DATA_DIR, "templates.json")
CHAT_MEMORY_FILE = os.path.join(APP_DATA_DIR, "chat_memory.json")
GAME_SCORES_FILE = os.path.join(APP_DATA_DIR, "game_scores.json")
TASKS_FILE = os.path.join(APP_DATA_DIR, "tasks.json")
FLASHCARDS_FILE = os.path.join(APP_DATA_DIR, "flashcards.json")
ICONS_DIR = "icons"

# --- Default Values ---
DEFAULT_KEYS = {
    "openai": "sk-your-default-openai-key",
    "gemini": "your-default-gemini-key",
    "anthropic": "your-default-anthropic-key",
    "perplexity": "your-default-perplexity-key",
    "grok": "your-default-grok-key"
}
DEFAULT_THEME_NAME = "Dark Cosmos (Image Style)"
DEFAULT_PREFS = {
    "theme": DEFAULT_THEME_NAME,
    "use_default_keys": True,
    "active_template": "No Template",
    "remember_messages": True,
    "ai_mindset_preset": "Neutral",
    "ai_mindset_custom": ""
}
WELCOME_QUOTES = [
    ("The beautiful thing about learning is that no one can take it away from you.", "B.B. King"),
    ("Education is the passport to the future, for tomorrow belongs to those who prepare for it today.", "Malcolm X"),
    ("Live as if you were to die tomorrow. Learn as if you were to live forever.", "Mahatma Gandhi"),
    ("The only thing that interferes with my learning is my education.", "Albert Einstein"),
    ("Tell me and I forget. Teach me and I remember. Involve me and I learn.", "Benjamin Franklin"),
    ("The mind is not a vessel to be filled, but a fire to be kindled.", "Plutarch")
]

# --- File Utility Functions ---
def ensure_file(path, default):
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(default, f, indent=2, ensure_ascii=False)

def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# --- Initialize Data Files ---
ensure_file(API_KEY_FILE, {})
ensure_file(PREF_FILE, DEFAULT_PREFS)
ensure_file(TEMPLATES_FILE, {"No Template": ""})
ensure_file(CHAT_MEMORY_FILE, [])
ensure_file(GAME_SCORES_FILE, {"quiz_high_score": 0})
ensure_file(TASKS_FILE, [])
ensure_file(FLASHCARDS_FILE, [])

if not os.path.exists(ICONS_DIR):
    os.makedirs(ICONS_DIR)

# --- Signals ---
class Signals(QObject):
    chat_reply = pyqtSignal(str, str)
    translate_done = pyqtSignal(str)
    book_gen_done = pyqtSignal(str)
    questions_gen_done = pyqtSignal(list)
    game_questions_done = pyqtSignal(list)

signals = Signals()

# --- Custom Thinking Label ---
class ThinkingLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.frames = ["🤔 .", "🤔 ..", "🤔 ...", "🤔 ..", "🤔 .", "🤔"]
        self.frame_index = 0
        self.base_text = "SarkarGPT Edu is thinking"
        
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._update_animation)
        
        self.pulse_anim = QPropertyAnimation(self, b"windowOpacity")
        self.pulse_anim.setDuration(800)
        self.pulse_anim.setStartValue(0.5)
        self.pulse_anim.setEndValue(1.0)
        self.pulse_anim.setLoopCount(-1)
        self.pulse_anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        
        self.setStyleSheet("font-style: italic; color: #e6b800; padding: 4px 10px;")
        self.hide()

    def _update_animation(self):
        self.frame_index = (self.frame_index + 1) % len(self.frames)
        self.setText(f"{self.base_text} {self.frames[self.frame_index]}")

    def start(self, base_text=None):
        if base_text:
            self.base_text = base_text
        self.frame_index = 0
        self.timer.start()
        self.pulse_anim.start()
        self.show()

    def stop(self):
        self.timer.stop()
        self.pulse_anim.stop()
        self.setWindowOpacity(1.0)
        self.hide()

# --- Theme Definitions ---
THEME_SETS = {
    "Dark Cosmos (Image Style)": {
        "bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #1F1F32, stop:1 #1A2642)",
        "card_bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #2a2a3e, stop:1 #20314e)",
        "accent": "#00bcd4", "text": "#e0e0e0",
        "user_text": "#e0e0e0", "ai_text": "#00bcd4",
        "border_dark": "rgba(0,188,212,0.3)", "shadow_dark": "rgba(0,0,0,0.5)",
        "glass": "rgba(0,188,212,0.08)", "glow": "rgba(0,188,212,0.35)",
        "sidebar_bg": "rgba(10, 15, 30, 0.6)",
        "is_dark": True
    },
    "Deep Ocean": {
        "bg": "#0B1D30",
        "card_bg": "#1A3B5A",
        "accent": "#00E0C7",
        "text": "#E0F4FF",
        "user_text": "#E0F4FF",
        "ai_text": "#00E0C7",
        "border_dark": "rgba(0, 224, 199, 0.4)",
        "shadow_dark": "rgba(0,0,0,0.5)",
        "glass": "rgba(0, 224, 199, 0.1)",
        "glow": "rgba(0, 224, 199, 0.4)",
        "sidebar_bg": "rgba(5, 15, 25, 0.7)",
        "is_dark": True
    },
    "Blue & White": {
        "bg": "#E0E5EC", "card_bg": "#ffffff", "accent": "#1E88E5", "text": "#2C3E50",
        "user_text": "#2C3E50", "ai_text": "#1E88E5",
        "border_light": "rgba(0,0,0,0.2)", "shadow_light": "rgba(0,0,0,0.15)",
        "glass": "rgba(30,136,229,0.08)", "glow": "rgba(30,136,229,0.45)",
        "sidebar_bg": "#DAE2EB",
        "is_dark": False
    },
    "Dark Green": {
        "bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0A281E, stop:1 #0F422C)",
        "card_bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #1a3a2a, stop:1 #1f4f3f)",
        "accent": "#2ECC71", "text": "#e8ffe9",
        "user_text": "#e8ffe9", "ai_text": "#2ECC71",
        "border_dark": "rgba(46,204,113,0.3)", "shadow_dark": "rgba(0,0,0,0.4)",
        "glass": "rgba(255,255,255,0.03)", "glow": "rgba(46,204,113,0.35)",
        "sidebar_bg": "rgba(5, 15, 10, 0.6)",
        "is_dark": True
    },
    "Light Green": {
        "bg": "#EBF8EE", "card_bg": "#ffffff", "accent": "#27AE60", "text": "#113322",
        "user_text": "#113322", "ai_text": "#27AE60",
        "border_light": "rgba(0,0,0,0.2)", "shadow_light": "rgba(0,0,0,0.15)",
        "glass": "rgba(39,174,96,0.08)", "glow": "rgba(39,174,96,0.35)",
        "sidebar_bg": "#E0F0E3",
        "is_dark": False
    },
    "Purple Glass": {
        "bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #230f36, stop:1 #421763)",
        "card_bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #3c2a4a, stop:1 #4f3f6f)",
        "accent": "#B845FF", "text": "#F0E6FF",
        "user_text": "#F0E6FF", "ai_text": "#B845FF",
        "border_dark": "rgba(184,69,255,0.3)", "shadow_dark": "rgba(0,0,0,0.4)",
        "glass": "rgba(255,255,255,0.04)", "glow": "rgba(184,69,255,0.35)",
        "sidebar_bg": "rgba(20, 5, 30, 0.6)",
        "is_dark": True
    },
    "Slate White Professional": {
        "bg": "#f0f2f5", "card_bg": "#ffffff", "accent": "#2b6bff", "text": "#222222",
        "user_text": "#222222", "ai_text": "#2b6bff",
        "border_light": "rgba(0,0,0,0.2)", "shadow_light": "rgba(0,0,0,0.15)",
        "glass": "rgba(43,107,255,0.08)", "glow": "rgba(43,107,255,0.15)",
        "sidebar_bg": "#F8F8F8",
        "is_dark": False
    }
}

# --- Image Utility Functions ---
def pil_to_qpixmap(pil_image, maxsize=None):
    if pil_image is None:
        return QPixmap()
    img = pil_image.copy()
    if maxsize:
        img.thumbnail(maxsize, Image.Resampling.LANCZOS)
    qim = ImageQt.ImageQt(img.convert("RGBA"))
    pix = QPixmap.fromImage(qim)
    return pix

def pil_to_base64(pil_image, format="PNG"):
    buf = io.BytesIO()
    pil_image.save(buf, format=format)
    return base64.b64encode(buf.getvalue()).decode("utf-8")

def get_icon_path(icon_name):
    path = os.path.join(ICONS_DIR, f"{icon_name}.png")
    if not os.path.exists(path):
        path = os.path.join(ICONS_DIR, "default_icon.png")
        if not os.path.exists(path):
            try:
                img = Image.new('RGBA', (32, 32), (0,0,0,0))
                img.save(path)
            except Exception:
                return ""
    return path


# --- Main Application Class ---
class SarkarGPTPro(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SarkarGPT Edu")
        self.resize(1600, 900)
        self.setWindowIcon(QIcon(get_icon_path("app_logo")))

        # --- Load Data ---
        self.saved_keys = load_json(API_KEY_FILE, {})
        self.prefs = load_json(PREF_FILE, DEFAULT_PREFS)
        self.templates = load_json(TEMPLATES_FILE, {"No Template": ""})
        self.chat_memory = load_json(CHAT_MEMORY_FILE, [])
        self.game_scores = load_json(GAME_SCORES_FILE, {"quiz_high_score": 0})
        self.tasks = load_json(TASKS_FILE, [])
        self.flashcards = load_json(FLASHCARDS_FILE, [])

        # --- Preferences ---
        self.use_defaults = self.prefs.get("use_default_keys", True)
        self.active_template = self.prefs.get("active_template", "No Template")
        self.remember_messages = self.prefs.get("remember_messages", True)
        self.current_theme = self.prefs.get("theme", DEFAULT_THEME_NAME)
        self.ai_mindset_preset = self.prefs.get("ai_mindset_preset", "Neutral")
        self.ai_mindset_custom = self.prefs.get("ai_mindset_custom", "")

        if self.current_theme not in THEME_SETS:
            self.current_theme = DEFAULT_THEME_NAME
            self.prefs['theme'] = DEFAULT_THEME_NAME
            save_json(PREF_FILE, self.prefs)

        self.current_theme_colors = THEME_SETS[self.current_theme]

        # --- State Variables ---
        self.streaming_timer = None
        self.pulse_anim = None
        self.model_queue = []
        self.chat_image_paths = []
        self.current_chat_images = []
        self.page_widgets = {}
        self.quiz_game_state = {
            "questions": [],
            "current_q": 0,
            "score": 0,
            "timer": None,
            "time_left": 0
        }
        self.flashcard_index = 0

        # --- Build UI ---
        self._build_ui()

        # --- Connect Signals ---
        signals.chat_reply.connect(self._on_chat_reply)
        signals.translate_done.connect(self._on_translate_done)
        signals.book_gen_done.connect(self._on_book_gen_done)
        signals.questions_gen_done.connect(self._on_questions_gen_done)
        signals.game_questions_done.connect(self._on_game_questions_done)

        self.apply_theme(self.current_theme)

    # --- UI Animation ---
    def _update_nav_selection(self, active_name):
        for name, btn in self.nav_buttons.items():
            if name == active_name:
                btn.setProperty("active", True)
            else:
                btn.setProperty("active", False)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _animate_nav_button_click(self, button):
        try:
            self.pop_anim_seq.stop()
        except:
            pass

        orig_rect = button.geometry()
        pop_rect = orig_rect.adjusted(-2, -2, 2, 2)
        pop_rect.moveCenter(orig_rect.center())

        self.pop_anim = QPropertyAnimation(button, b"geometry")
        self.pop_anim.setDuration(120)
        self.pop_anim.setStartValue(orig_rect)
        self.pop_anim.setEndValue(pop_rect)
        self.pop_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

        self.pop_anim_return = QPropertyAnimation(button, b"geometry")
        self.pop_anim_return.setDuration(150)
        self.pop_anim_return.setStartValue(pop_rect)
        self.pop_anim_return.setEndValue(orig_rect)
        self.pop_anim_return.setEasingCurve(QEasingCurve.Type.InOutCubic)

        self.pop_anim_seq = QSequentialAnimationGroup()
        self.pop_anim_seq.addAnimation(self.pop_anim)
        self.pop_anim_seq.addAnimation(self.pop_anim_return)
        self.pop_anim_seq.start()

    def _switch_page(self, new_widget, button_name):
        current_widget = self.stack.currentWidget()
        if current_widget == new_widget:
            return

        self._update_nav_selection(button_name)
        if button_name in self.nav_buttons:
            self._animate_nav_button_click(self.nav_buttons[button_name])

        self.fade_out = QPropertyAnimation(current_widget, b"windowOpacity")
        self.fade_out.setDuration(200)
        self.fade_out.setStartValue(1.0)
        self.fade_out.setEndValue(0.0)
        self.fade_out.setEasingCurve(QEasingCurve.Type.InOutCubic)
        
        self.fade_out.finished.connect(lambda: self._finish_page_transition(new_widget))
        self.fade_out.start()

    def _finish_page_transition(self, new_widget):
        new_widget.setWindowOpacity(0.0)
        self.stack.setCurrentWidget(new_widget)

        self.fade_in = QPropertyAnimation(new_widget, b"windowOpacity")
        self.fade_in.setDuration(200)
        self.fade_in.setStartValue(0.0)
        self.fade_in.setEndValue(1.0)
        self.fade_in.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.fade_in.start()

    # --- Main UI Construction ---
    def _build_ui(self):
        self.main_stack = QStackedWidget(self)
        self.setCentralWidget(self.main_stack)

        self.welcome_screen = self._create_welcome_screen()
        self.main_app_widget = self._create_main_app_widget()

        self.main_stack.addWidget(self.welcome_screen)
        self.main_stack.addWidget(self.main_app_widget)

        self.main_stack.setCurrentWidget(self.welcome_screen)

    def _create_welcome_screen(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(50, 50, 50, 50)
        layout.setSpacing(25)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("SarkarGPT Edu")
        title.setObjectName("WelcomeTitle")
        title.setFont(QFont("Inter", 48, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        logo = QLabel("🎓")
        logo.setFont(QFont("Inter", 60))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)

        quote_card = QFrame()
        quote_card.setObjectName("WelcomeQuoteCard")
        quote_card.setMinimumWidth(600)
        quote_layout = QVBoxLayout(quote_card)
        quote_layout.setSpacing(15)
        
        quote, author = random.choice(WELCOME_QUOTES)
        
        self.quote_label = QLabel(f"\"{quote}\"")
        self.quote_label.setObjectName("WelcomeQuote")
        self.quote_label.setFont(QFont("Inter", 16, QFont.Weight.Medium))
        self.quote_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.quote_label.setWordWrap(True)
        
        self.author_label = QLabel(f"— {author}")
        self.author_label.setObjectName("WelcomeAuthor")
        self.author_label.setFont(QFont("Inter", 12, QFont.Weight.Normal))
        self.author_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        
        quote_layout.addWidget(self.quote_label)
        quote_layout.addWidget(self.author_label)

        start_button = QPushButton("Get Started")
        start_button.setObjectName("GetStartedButton")
        start_button.setMinimumHeight(50)
        start_button.setFont(QFont("Inter", 14, QFont.Weight.Bold))
        start_button.setFixedWidth(300)
        start_button.clicked.connect(self._show_main_app)

        layout.addWidget(logo)
        layout.addWidget(title)
        layout.addSpacing(20)
        layout.addWidget(quote_card, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(20)
        layout.addWidget(start_button, 0, Qt.AlignmentFlag.AlignHCenter)

        return w

    def _show_main_app(self):
        self.fade_out = QPropertyAnimation(self.welcome_screen, b"windowOpacity")
        self.fade_out.setDuration(250)
        self.fade_out.setStartValue(1.0)
        self.fade_out.setEndValue(0.0)
        self.fade_out.setEasingCurve(QEasingCurve.Type.InOutCubic)
        
        self.fade_out.finished.connect(self._finish_welcome_transition)
        self.fade_out.start()

    def _finish_welcome_transition(self):
        self.main_app_widget.setWindowOpacity(0.0)
        self.main_stack.setCurrentWidget(self.main_app_widget)

        self.fade_in = QPropertyAnimation(self.main_app_widget, b"windowOpacity")
        self.fade_in.setDuration(250)
        self.fade_in.setStartValue(0.0)
        self.fade_in.setEndValue(1.0)
        self.fade_in.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.fade_in.start()

    def _create_main_app_widget(self):
        root = QWidget()
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(12)

        # --- Sidebar ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(240)
        s_layout = QVBoxLayout(sidebar)
        s_layout.setSpacing(8)
        s_layout.setContentsMargins(10, 10, 10, 10)

        title_layout = QHBoxLayout()
        app_logo_label = QLabel("🎓")
        app_logo_label.setFont(QFont("Inter", 24))
        title_layout.addWidget(app_logo_label)
        
        title_text = QLabel("SarkarGPT Edu")
        title_text.setObjectName("AppTitleText")
        title_text.setFont(QFont("Inter", 14, QFont.Weight.Bold))
        title_layout.addWidget(title_text)
        title_layout.addStretch()
        s_layout.addLayout(title_layout)
        s_layout.addSpacing(20)

        # --- Navigation Buttons ---
        self.nav_buttons = {}
        nav_items = [
            ("Home", "🏠"),
            ("Study Tools", "🧠"),
            ("Games & Quizzes", "🎮"),
            ("Task Automation", "🤖"),
            ("Green Tech", "♻️"),
            ("Book Maker", "📖"),
            ("Translator", "🌍"),
            ("Templates", "🧩")
        ]
        for name, emoji in nav_items:
            btn = QPushButton(f"{emoji}    {name}")
            btn.setFixedHeight(40)
            s_layout.addWidget(btn)
            self.nav_buttons[name] = btn

        s_layout.addStretch()

        self.status_label = QLabel("Status: Ready")
        self.status_label.setStyleSheet("font-size:9pt; color:gray; padding-left: 5px;")
        s_layout.addWidget(self.status_label)

        # --- Main Stacked Widget ---
        self.stack = QStackedWidget()
        self.stack.setContentsMargins(8, 8, 8, 8)

        # --- Create Pages ---
        self.page_chat = self._page_chat()
        self.page_study_tools = self._page_study_tools()
        self.page_edugames = self._page_edugames()
        self.page_automation = self._page_automation()
        self.page_green_tech = self._page_green_tech()
        self.page_book_maker = self._page_book_maker()
        self.page_translator = self._page_translator()
        self.page_templates = self._page_templates()
        self.page_settings = self._page_settings()

        # --- Add Pages to Stack and Map ---
        self.page_widgets = {
            "Home": self.page_chat,
            "Study Tools": self.page_study_tools,
            "Games & Quizzes": self.page_edugames,
            "Task Automation": self.page_automation,
            "Green Tech": self.page_green_tech,
            "Book Maker": self.page_book_maker,
            "Translator": self.page_translator,
            "Templates": self.page_templates,
            "Settings": self.page_settings
        }
        
        for page in self.page_widgets.values():
            self.stack.addWidget(page)
            page.setWindowOpacity(0.0)
        
        self.page_chat.setWindowOpacity(1.0)

        # --- Connect Nav Buttons ---
        for name in nav_items:
            btn_name = name[0]
            widget = self.page_widgets[btn_name]
            self.nav_buttons[btn_name].clicked.connect(
                partial(self._switch_page, widget, btn_name)
            )

        # --- Settings Button ---
        settings_btn = QPushButton("⚙️ Settings")
        settings_btn.setFixedHeight(40)
        s_layout.addWidget(settings_btn)
        settings_btn.clicked.connect(
            partial(self._switch_page, self.page_settings, "Settings")
        )
        self.nav_buttons["Settings"] = settings_btn

        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.stack, 1)

        self._update_nav_selection("Home")
        return root

    # --- Page Creation Methods ---

    def _page_chat(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0,0,0,0)

        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(8, 8, 8, 8)
        header_layout.addWidget(QLabel("Chat / Home"))
        header_layout.addStretch()
        header_layout.addWidget(self._create_floating_card("Model", "Multi-Model", "#1e88e5"))
        header_layout.addWidget(self._create_floating_card("Status", "Ready", "#00bcd4"))
        layout.addLayout(header_layout)
        layout.addSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setContentsMargins(8, 0, 8, 0)

        left_area = QWidget(); left_layout = QVBoxLayout(left_area); left_layout.setContentsMargins(0,0,0,0)

        mindset_group = QGroupBox("AI Mindset Customization")
        mindset_group.setObjectName("AImindsetGroup")
        mindset_layout = QFormLayout(mindset_group)

        self.ai_mindset_preset_combo = QComboBox()
        self.ai_mindset_preset_combo.addItems(["Neutral", "Creative", "Formal", "Technical", "Sarcastic", "Philosophical", "Humorous", "Helpful Student Tutor"])
        self.ai_mindset_preset_combo.setCurrentText(self.ai_mindset_preset)
        self.ai_mindset_preset_combo.currentTextChanged.connect(self._on_mindset_preset_changed)
        mindset_layout.addRow("Preset:", self.ai_mindset_preset_combo)

        self.ai_mindset_custom_input = QLineEdit()
        self.ai_mindset_custom_input.setPlaceholderText("e.g., Act as a physics tutor for a 10th grader")
        self.ai_mindset_custom_input.setText(self.ai_mindset_custom)
        self.ai_mindset_custom_input.textChanged.connect(self._on_mindset_custom_changed)
        mindset_layout.addRow("Custom:", self.ai_mindset_custom_input)

        self.always_remember_checkbox = QCheckBox("Always Remember History")
        self.always_remember_checkbox.setChecked(self.remember_messages)
        self.always_remember_checkbox.toggled.connect(self._toggle_remember_default)
        mindset_layout.addRow(self.always_remember_checkbox)

        left_layout.addWidget(mindset_group)
        left_layout.addSpacing(10)

        self.chat_output = QTextEdit(); self.chat_output.setReadOnly(True)
        self.chat_output.setObjectName("ChatOutput")
        left_layout.addWidget(self.chat_output)

        self.thinking_label = ThinkingLabel()
        left_layout.addWidget(self.thinking_label)

        self.chat_input = QTextEdit(); self.chat_input.setFixedHeight(110)
        self.chat_input.setObjectName("ChatInput")
        self.chat_input.setPlaceholderText("Type your message here...")
        left_layout.addWidget(self.chat_input)

        self.chat_image_list = QListWidget()
        self.chat_image_list.setObjectName("ChatImageList")
        self.chat_image_list.setFixedHeight(60)
        self.chat_image_list.setFlow(QListWidget.Flow.LeftToRight)
        self.chat_image_list.hide()
        left_layout.addWidget(self.chat_image_list)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 4, 0, 0)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self._send_chat)
        controls.addWidget(self.send_button)
        
        self.btn_attach_img = QPushButton("Attach (Max 20)")
        self.btn_attach_img.clicked.connect(self._attach_chat_images)
        controls.addWidget(self.btn_attach_img)

        self.btn_clear_img = QPushButton("Clear Images")
        self.btn_clear_img.clicked.connect(self._clear_chat_images)
        controls.addWidget(self.btn_clear_img)

        self.regen_button = QPushButton("Regenerate Last")
        self.regen_button.clicked.connect(self._regenerate_last)
        controls.addWidget(self.regen_button)
        self.clear_memory_button = QPushButton("Clear Memory")
        self.clear_memory_button.clicked.connect(self._clear_memory)
        controls.addWidget(self.clear_memory_button)
        controls.addStretch()
        left_layout.addLayout(controls)

        splitter.addWidget(left_area)

        right_area = QWidget(); right_layout = QVBoxLayout(right_area); right_layout.setContentsMargins(0,0,0,0)

        model_selection_group = QGroupBox("Model Selection")
        model_selection_layout = QFormLayout(model_selection_group)
        
        self.model_combos = {}
        
        self.model_groups_new = {
            "OpenAI": [
                "OpenAI GPT-4o", "OpenAI GPT-4o-mini", "OpenAI GPT-4 Turbo", "OpenAI GPT-3.5 Turbo"
            ],
            "Gemini": [
                "Gemini 2.5 Pro", "Gemini 2.5 Flash", "Gemini 2.5 Flash Lite", "Gemini 2.0 Flash",
                "Gemini 1.5 Pro", "Gemini 1.5 Flash", "Gemini 1.0 Pro"
            ],
            "Anthropic": [
                "Claude Opus 4.1", "Claude Sonnet 4", "Claude Haiku 3.5",
                "Claude 3 Opus", "Claude 3 Sonnet", "Claude 3 Haiku"
            ],
            "Perplexity": [
                "Sonar Huge 128k (Online)", "Sonar Large 128k (Online)", "Sonar Small 128k (Online)",
                "Sonar Deep Research", "Sonar Reasoning Pro", "Sonar Reasoning", "Sonar Pro",
                "Sonar Large Chat", "Sonar Small Chat"
            ],
            "Grok": [
                "Grok 4", "Grok 3", "Grok 3 Mini"
            ],
            "Open Source (via PPLX)": [
                "Llama 3.1 405B", "Llama 3.1 70B", "Llama 3.1 8B",
                "Mixtral 8x7B Instruct", "Mistral 7B Instruct", "Code Llama 34B"
            ]
        }

        for group_name, models in self.model_groups_new.items():
            combo = QComboBox()
            combo.addItems(["--- Select Model ---"] + models)
            combo.setObjectName(f"ModelCombo_{group_name}")
            self.model_combos[group_name] = combo
            model_selection_layout.addRow(f"{group_name}:", combo)

        right_layout.addWidget(model_selection_group)
        right_layout.addSpacing(10)

        template_group = QGroupBox("Active Templates (multi-select)")
        template_layout = QVBoxLayout(template_group)
        self.template_quick_list = QListWidget()
        self.template_quick_list.setObjectName("TemplateQuickList")
        self.template_quick_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self._refresh_templates_quick()
        template_layout.addWidget(self.template_quick_list)
        right_layout.addWidget(template_group)

        memory_group = QGroupBox("Conversation Memory (recent)")
        memory_layout = QVBoxLayout(memory_group)
        self.memory_list = QListWidget()
        self.memory_list.setObjectName("MemoryList")
        self._refresh_memory_list()
        memory_layout.addWidget(self.memory_list)
        self.load_memory_button = QPushButton("Load Selected into Input")
        self.load_memory_button.clicked.connect(self._load_selected_memory)
        memory_layout.addWidget(self.load_memory_button)
        right_layout.addWidget(memory_group)

        splitter.addWidget(right_area)
        splitter.setSizes([900, 300])
        layout.addWidget(splitter)
        return w

    def _page_study_tools(self):
        w = QWidget()
        l = QVBoxLayout(w)
        h = QLabel("🧠 Interactive Study Tools");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(h)

        tabs = QTabWidget()
        tabs.addTab(self._create_study_flashcard_tab(), "Flashcard Deck")
        tabs.addTab(self._create_question_maker_tab(), "❓ Question Maker")
        l.addWidget(tabs)
        return w

    def _create_study_flashcard_tab(self):
        w = QWidget()
        main_layout = QHBoxLayout(w)
        main_layout.setContentsMargins(10, 10, 10, 10)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_widget.setFixedWidth(350)
        
        deck_group = QGroupBox("Flashcard Deck")
        deck_layout = QVBoxLayout(deck_group)
        self.flashcard_list = QListWidget()
        self.flashcard_list.itemClicked.connect(self._on_flashcard_selected)
        deck_layout.addWidget(self.flashcard_list)
        left_layout.addWidget(deck_group)

        add_group = QGroupBox("Add/Edit Card")
        add_layout = QFormLayout(add_group)
        self.flashcard_front_input = QLineEdit()
        self.flashcard_front_input.setPlaceholderText("Term or Question")
        self.flashcard_back_input = QTextEdit()
        self.flashcard_back_input.setPlaceholderText("Definition or Answer")
        self.flashcard_back_input.setFixedHeight(100)
        add_layout.addRow("Front:", self.flashcard_front_input)
        add_layout.addRow("Back:", self.flashcard_back_input)
        
        btn_layout = QHBoxLayout()
        self.flashcard_btn_add = QPushButton("Add New")
        self.flashcard_btn_add.clicked.connect(self._flashcard_add)
        self.flashcard_btn_save = QPushButton("Save Edit")
        self.flashcard_btn_save.clicked.connect(self._flashcard_save)
        self.flashcard_btn_delete = QPushButton("Delete")
        self.flashcard_btn_delete.clicked.connect(self._flashcard_delete)
        btn_layout.addWidget(self.flashcard_btn_add)
        btn_layout.addWidget(self.flashcard_btn_save)
        btn_layout.addWidget(self.flashcard_btn_delete)
        add_layout.addRow(btn_layout)
        
        left_layout.addWidget(add_group)
        main_layout.addWidget(left_widget)
        
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.flashcard_viewer = QFrame()
        self.flashcard_viewer.setObjectName("FlashcardViewer")
        self.flashcard_viewer.setFixedSize(500, 300)
        card_layout = QVBoxLayout(self.flashcard_viewer)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.flashcard_label = QLabel("Select a card or add one to start studying!")
        self.flashcard_label.setObjectName("FlashcardLabel")
        self.flashcard_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.flashcard_label.setWordWrap(True)
        card_layout.addWidget(self.flashcard_label)
        
        right_layout.addWidget(self.flashcard_viewer)
        
        viewer_btns = QHBoxLayout()
        viewer_btns.setSpacing(15)
        self.flashcard_btn_prev = QPushButton("⬅️ Prev")
        self.flashcard_btn_prev.clicked.connect(self._flashcard_prev)
        self.flashcard_btn_flip = QPushButton("🔄 Flip")
        self.flashcard_btn_flip.clicked.connect(self._flashcard_flip)
        self.flashcard_btn_next = QPushButton("Next ➡️")
        self.flashcard_btn_next.clicked.connect(self._flashcard_next)
        
        viewer_btns.addStretch()
        viewer_btns.addWidget(self.flashcard_btn_prev)
        viewer_btns.addWidget(self.flashcard_btn_flip)
        viewer_btns.addWidget(self.flashcard_btn_next)
        viewer_btns.addStretch()
        
        right_layout.addLayout(viewer_btns)
        main_layout.addWidget(right_widget, 1)

        self._load_flashcards()
        return w

    def _create_question_maker_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(10, 10, 10, 10)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        controls_widget = QWidget()
        controls_widget.setFixedWidth(350)
        controls_layout = QVBoxLayout(controls_widget)
        
        q_group = QGroupBox("Question Generation Setup")
        q_form = QFormLayout(q_group)
        
        self.q_model_combo = QComboBox()
        self.q_model_combo.addItems(["Gemini 2.5 Flash", "OpenAI GPT-4o-mini", "Claude Haiku 3.5"])
        q_form.addRow("AI Model:", self.q_model_combo)
        
        self.q_topic_input = QLineEdit()
        self.q_topic_input.setPlaceholderText("e.g., 'The Krebs Cycle', 'Shakespeare's Sonnets'")
        q_form.addRow("Topic:", self.q_topic_input)

        self.q_type_combo = QComboBox()
        self.q_type_combo.addItems(["Multiple Choice (4 options)", "True/False", "Short Answer (with Answer Key)", "Fill-in-the-Blank (with blanks)"])
        q_form.addRow("Question Type:", self.q_type_combo)

        self.q_diff_combo = QComboBox()
        self.q_diff_combo.addItems(["Easy (High School)", "Medium (Undergrad)", "Hard (Expert)"])
        q_form.addRow("Difficulty:", self.q_diff_combo)
        
        self.q_count_spin = QSpinBox()
        self.q_count_spin.setRange(1, 50)
        self.q_count_spin.setValue(10)
        q_form.addRow("Number of Questions:", self.q_count_spin)

        self.q_time_input = QLineEdit()
        self.q_time_input.setPlaceholderText("e.g., '19th Century', 'Modern Physics'")
        q_form.addRow("Time Period/Context:", self.q_time_input)

        self.q_btn_generate = QPushButton("Generate Questions")
        self.q_btn_generate.clicked.connect(self._generate_questions)
        q_form.addRow(self.q_btn_generate)
        
        controls_layout.addWidget(q_group)
        controls_layout.addStretch()
        splitter.addWidget(controls_widget)

        results_widget = QWidget()
        results_layout = QVBoxLayout(results_widget)
        
        results_layout.addWidget(QLabel("Generated Questions & Answers"))
        
        self.q_results_output = QTextEdit()
        self.q_results_output.setReadOnly(True)
        self.q_results_output.setPlaceholderText("Generated questions will appear here...")
        self.q_results_output.setObjectName("QuestionOutput")
        results_layout.addWidget(self.q_results_output)
        
        self.q_gen_status = QLabel("Ready")
        self.q_gen_status.setStyleSheet("font-style: italic; color: #888;")
        results_layout.addWidget(self.q_gen_status)
        
        splitter.addWidget(results_widget)
        
        layout.addWidget(splitter)
        return w

    def _page_edugames(self):
        w = QWidget()
        l = QVBoxLayout(w)
        h = QLabel("🎮 Games & Quizzes");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(h)
        
        tabs = QTabWidget()
        tabs.addTab(self._create_quiz_game_tab(), "Interactive Quiz")
        
        placeholder_tab = QWidget()
        placeholder_layout = QVBoxLayout(placeholder_tab)
        placeholder_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder_label = QLabel("More educational games coming soon!")
        placeholder_label.setFont(QFont("Inter", 14))
        placeholder_label.setStyleSheet("color: #888;")
        placeholder_layout.addWidget(placeholder_label)
        tabs.addTab(placeholder_tab, "More Games")
        
        l.addWidget(tabs)
        return w

    def _create_quiz_game_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 10, 10, 10)
        
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        setup_widget = QWidget()
        setup_widget.setFixedWidth(350)
        setup_layout = QVBoxLayout(setup_widget)
        
        setup_group = QGroupBox("New Game Setup")
        setup_form = QFormLayout(setup_group)
        
        self.game_model_combo = QComboBox()
        self.game_model_combo.addItems(["Gemini 2.5 Flash", "OpenAI GPT-4o-mini", "Claude Haiku 3.5"])
        setup_form.addRow("AI Model:", self.game_model_combo)
        
        self.game_topic_input = QLineEdit("Solar System")
        setup_form.addRow("Quiz Topic:", self.game_topic_input)
        
        self.game_diff_combo = QComboBox()
        self.game_diff_combo.addItems(["Easy", "Medium", "Hard"])
        setup_form.addRow("Difficulty:", self.game_diff_combo)
        
        self.game_q_count_spin = QSpinBox()
        self.game_q_count_spin.setRange(5, 20)
        self.game_q_count_spin.setValue(10)
        setup_form.addRow("Num. Questions:", self.game_q_count_spin)

        self.game_time_spin = QSpinBox()
        self.game_time_spin.setRange(10, 60)
        self.game_time_spin.setValue(30)
        self.game_time_spin.setSuffix(" sec/question")
        setup_form.addRow("Time Limit:", self.game_time_spin)
        
        self.game_btn_start = QPushButton("Start New Game")
        self.game_btn_start.clicked.connect(self._game_start)
        setup_form.addRow(self.game_btn_start)
        
        setup_layout.addWidget(setup_group)
        
        score_group = QGroupBox("Scoreboard")
        score_layout = QFormLayout(score_group)
        self.game_score_label = QLabel("0")
        self.game_highscore_label = QLabel(str(self.game_scores.get("quiz_high_score", 0)))
        score_layout.addRow("Current Score:", self.game_score_label)
        score_layout.addRow("High Score:", self.game_highscore_label)
        setup_layout.addWidget(score_group)
        setup_layout.addStretch()
        
        main_splitter.addWidget(setup_widget)
        
        game_widget = QWidget()
        game_layout = QVBoxLayout(game_widget)
        
        self.game_status_label = QLabel("Setup a new game to begin!")
        self.game_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.game_status_label.setObjectName("GameStatusLabel")
        game_layout.addWidget(self.game_status_label)
        
        self.game_timer_label = QLabel("Time: --")
        self.game_timer_label.setObjectName("GameTimerLabel")
        self.game_timer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        game_layout.addWidget(self.game_timer_label)

        self.game_question_label = QLabel("")
        self.game_question_label.setWordWrap(True)
        self.game_question_label.setObjectName("GameQuestionLabel")
        game_layout.addWidget(self.game_question_label)
        
        self.game_radio_group = []
        self.game_answer_groupbox = QGroupBox("Answers")
        answer_layout = QVBoxLayout(self.game_answer_groupbox)
        for i in range(4):
            rb = QRadioButton(f"Answer {i+1}")
            self.game_radio_group.append(rb)
            answer_layout.addWidget(rb)
        self.game_answer_groupbox.hide()
        game_layout.addWidget(self.game_answer_groupbox)
        
        self.game_btn_submit = QPushButton("Submit Answer")
        self.game_btn_submit.clicked.connect(self._game_submit_answer)
        self.game_btn_submit.hide()
        game_layout.addWidget(self.game_btn_submit)
        
        game_layout.addStretch()
        main_splitter.addWidget(game_widget)

        l.addWidget(main_splitter)
        return w

    def _page_automation(self):
        w = QWidget()
        l = QVBoxLayout(w)
        h = QLabel("🤖 Task Automation");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(h)
        
        l.addWidget(QLabel("A simple To-Do list to help you manage your tasks."))
        
        add_layout = QHBoxLayout()
        self.task_input = QLineEdit()
        self.task_input.setPlaceholderText("Enter a new task...")
        self.task_input.returnPressed.connect(self._task_add)
        self.task_btn_add = QPushButton("Add Task")
        self.task_btn_add.clicked.connect(self._task_add)
        add_layout.addWidget(self.task_input, 1)
        add_layout.addWidget(self.task_btn_add)
        l.addLayout(add_layout)
        
        self.task_list = QListWidget()
        self.task_list.setObjectName("TaskList")
        l.addWidget(self.task_list)
        
        btn_layout = QHBoxLayout()
        self.task_btn_remove_comp = QPushButton("Remove Completed")
        self.task_btn_remove_comp.clicked.connect(self._task_remove_completed)
        self.task_btn_clear = QPushButton("Clear All")
        self.task_btn_clear.clicked.connect(self._task_clear_all)
        btn_layout.addStretch()
        btn_layout.addWidget(self.task_btn_remove_comp)
        btn_layout.addWidget(self.task_btn_clear)
        l.addLayout(btn_layout)
        
        self._load_tasks()
        return w

    def _page_green_tech(self):
        w = QWidget()
        l = QVBoxLayout(w)
        h = QLabel("♻️ Green Tech Calculator");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(h)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("CardScrollArea")
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(scroll_content)
        l.addWidget(scroll)

        calc_group = QGroupBox("Annual Carbon Footprint Estimator")
        calc_form = QFormLayout(calc_group)
        calc_form.setSpacing(15)

        self.green_car_spin = QSpinBox()
        self.green_car_spin.setRange(0, 2000)
        self.green_car_spin.setSuffix(" km/week (avg)")
        self.green_car_spin.setValue(150)
        calc_form.addRow("🚗 Car Travel:", self.green_car_spin)
        
        self.green_flights_spin = QSpinBox()
        self.green_flights_spin.setRange(0, 500)
        self.green_flights_spin.setSuffix(" hours/year")
        self.green_flights_spin.setValue(10)
        calc_form.addRow("✈️ Air Travel:", self.green_flights_spin)
        
        self.green_electric_spin = QSpinBox()
        self.green_electric_spin.setRange(0, 5000)
        self.green_electric_spin.setSuffix(" kWh/month")
        self.green_electric_spin.setValue(250)
        calc_form.addRow("💡 Electricity:", self.green_electric_spin)

        self.green_diet_combo = QComboBox()
        self.green_diet_combo.addItems(["Vegan", "Vegetarian", "Low Meat", "Medium Meat", "High Meat"])
        self.green_diet_combo.setCurrentText("Medium Meat")
        calc_form.addRow("🍔 Diet:", self.green_diet_combo)
        
        self.green_waste_spin = QSpinBox()
        self.green_waste_spin.setRange(0, 100)
        self.green_waste_spin.setSuffix(" kg/month")
        self.green_waste_spin.setValue(20)
        calc_form.addRow("🗑️ Waste:", self.green_waste_spin)
        
        scroll_layout.addWidget(calc_group)
        
        self.green_btn_calc = QPushButton("Calculate Footprint")
        self.green_btn_calc.clicked.connect(self._green_calculate)
        scroll_layout.addWidget(self.green_btn_calc)
        
        self.green_result_group = QGroupBox("Your Estimated Footprint")
        self.green_result_group.hide()
        result_layout = QVBoxLayout(self.green_result_group)
        
        self.green_result_label = QLabel("10.5 tonnes CO2e / year")
        self.green_result_label.setObjectName("GreenResultLabel")
        self.green_result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        result_layout.addWidget(self.green_result_label)
        
        self.green_avg_label = QLabel("<i>(For comparison, the world average is ~4.8t, and the US average is ~15t)</i>")
        self.green_avg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.green_avg_label.setWordWrap(True)
        result_layout.addWidget(self.green_avg_label)
        scroll_layout.addWidget(self.green_result_group)
        
        scroll_layout.addStretch()
        return w

    def _page_book_maker(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(8, 8, 8, 8)
        
        h = QLabel("📖 Book Maker");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); layout.addWidget(h)

        self.book_tabs = QTabWidget()
        self.book_tabs.addTab(self._create_book_maker_tab(), "Book Editor")
        
        layout.addWidget(self.book_tabs)
        return w

    def _create_book_maker_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(5, 10, 5, 5)

        header_layout = QHBoxLayout()
        header_layout.addWidget(self._create_floating_card("Book Title", "My AI Book", "#1e88e5"))
        header_layout.addWidget(self._create_floating_card("Author", "EduPro", "#00bcd4"))
        self.book_chapter_count_card = self._create_floating_card("Chapters", "0", "#2ECC71")
        header_layout.addWidget(self.book_chapter_count_card)
        header_layout.addStretch()
        layout.addLayout(header_layout)
        layout.addSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        controls_widget = QWidget()
        controls_layout = QVBoxLayout(controls_widget)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setObjectName("BookScrollArea")

        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setSpacing(15)

        info_group = QGroupBox("Book Information")
        info_layout = QFormLayout(info_group)
        self.book_title_input = QLineEdit("My AI Book")
        self.book_title_input.textChanged.connect(lambda t: self._update_floating_card("Book Title", t or "..."))
        self.book_author_input = QLineEdit("SarkarGPT Edu")
        self.book_author_input.textChanged.connect(lambda t: self._update_floating_card("Author", t or "..."))
        info_layout.addRow("Title:", self.book_title_input)
        info_layout.addRow("Author:", self.book_author_input)
        scroll_layout.addWidget(info_group)

        content_group = QGroupBox("Book Content")
        content_layout = QFormLayout(content_group)
        self.book_preface_input = QTextEdit()
        self.book_preface_input.setPlaceholderText("Enter preface (optional)...")
        self.book_preface_input.setFixedHeight(100)
        self.book_intro_input = QTextEdit()
        self.book_intro_input.setPlaceholderText("Enter main introduction (optional)...")
        self.book_intro_input.setFixedHeight(150)
        self.book_conclusion_input = QTextEdit()
        self.book_conclusion_input.setPlaceholderText("Enter conclusion (optional)...")
        self.book_conclusion_input.setFixedHeight(150)
        content_layout.addRow("Preface:", self.book_preface_input)
        content_layout.addRow("Introduction:", self.book_intro_input)
        content_layout.addRow("Conclusion:", self.book_conclusion_input)
        scroll_layout.addWidget(content_group)

        chapter_group = QGroupBox("Chapters (Add in order)")
        chapter_layout = QVBoxLayout(chapter_group)
        self.book_chapter_list = QListWidget()
        self.book_chapter_list.setFixedHeight(150)
        chapter_layout.addWidget(self.book_chapter_list)

        chapter_add_layout = QHBoxLayout()
        self.book_chapter_input = QLineEdit()
        self.book_chapter_input.setPlaceholderText("Enter chapter title...")
        chapter_add_layout.addWidget(self.book_chapter_input)
        self.book_chapter_add_btn = QPushButton("Add")
        self.book_chapter_add_btn.clicked.connect(self._book_add_chapter)
        chapter_add_layout.addWidget(self.book_chapter_add_btn)
        chapter_layout.addLayout(chapter_add_layout)

        self.book_chapter_remove_btn = QPushButton("Remove Selected")
        self.book_chapter_remove_btn.clicked.connect(self._book_remove_chapter)
        chapter_layout.addWidget(self.book_chapter_remove_btn)
        scroll_layout.addWidget(chapter_group)

        ai_group = QGroupBox("AI Generation")
        ai_layout = QFormLayout(ai_group)
        self.book_difficulty_combo = QComboBox()
        self.book_difficulty_combo.addItems(["Childish (Simple)", "Beginner (Easy)", "Intermediate (Detailed)", "Advanced (Complex)", "Expert (Academic)"])
        self.book_difficulty_combo.setCurrentIndex(2)
        self.book_style_combo = QComboBox()
        self.book_style_combo.addItems(["Standard Textbook", "Modern Minimalist", "Classic Novel", "Conversational Tutor"])
        ai_layout.addRow("Difficulty:", self.book_difficulty_combo)
        ai_layout.addRow("Style:", self.book_style_combo)

        self.book_custom_instructions = QTextEdit()
        self.book_custom_instructions.setPlaceholderText("Enter any other custom instructions for the AI author (e.g., 'write in the first person', 'focus on practical examples')...")
        self.book_custom_instructions.setFixedHeight(100)
        ai_layout.addRow("Custom Instructions:", self.book_custom_instructions)

        scroll_layout.addWidget(ai_group)

        scroll_area.setWidget(scroll_content)
        controls_layout.addWidget(scroll_area)
        splitter.addWidget(controls_widget)

        editor_widget = QFrame()
        editor_layout = QVBoxLayout(editor_widget)

        editor_header = QHBoxLayout()
        editor_header.addWidget(QLabel("Generated Book Content (Editable)"))
        editor_header.addStretch()
        self.book_gen_status = QLabel("Ready")
        self.book_gen_status.setStyleSheet("color: #888;")
        editor_header.addWidget(self.book_gen_status)
        editor_layout.addLayout(editor_header)

        self.book_content_editor = QTextEdit()
        self.book_content_editor.setObjectName("BookContentEditor")
        self.book_content_editor.setPlaceholderText("Generated book content will appear here...")
        editor_layout.addWidget(self.book_content_editor)

        editor_actions = QHBoxLayout()
        self.book_generate_btn = QPushButton("Generate Book (AI)")
        self.book_generate_btn.clicked.connect(self._book_generate_ai)
        editor_actions.addWidget(self.book_generate_btn)
        self.book_save_pdf_btn = QPushButton("Save Book as PDF")
        self.book_save_pdf_btn.clicked.connect(self._save_book_pdf)
        editor_actions.addWidget(self.book_save_pdf_btn)
        editor_layout.addLayout(editor_actions)

        splitter.addWidget(editor_widget)
        splitter.setSizes([450, 750])

        layout.addWidget(splitter)
        return w

    def _page_translator(self):
        w = QWidget(); l = QVBoxLayout(w)
        title = QLabel("🌍 Translator");
        title.setObjectName("PageTitle")
        title.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(title)
        grid = QGridLayout()
        grid.addWidget(QLabel("From:"), 0, 0)
        self.from_lang = QComboBox()
        langs = ["auto","english","hindi","french","german","spanish","chinese (simplified)","japanese","russian","bengali","arabic","portuguese","italian","korean"]
        self.from_lang.addItems(langs)
        grid.addWidget(self.from_lang, 0, 1)
        grid.addWidget(QLabel("To:"), 0, 2)
        self.to_lang = QComboBox()
        self.to_lang.addItems(langs[1:])
        self.to_lang.setCurrentText("english")
        grid.addWidget(self.to_lang, 0, 3)
        l.addLayout(grid)
        mid = QHBoxLayout()
        self.trans_in = QTextEdit(); self.trans_in.setObjectName("TranslatorInput")
        mid.addWidget(self.trans_in)
        self.trans_out = QTextEdit(); self.trans_out.setReadOnly(True); self.trans_out.setObjectName("TranslatorOutput")
        mid.addWidget(self.trans_out)
        l.addLayout(mid)
        btns = QHBoxLayout()
        self.btn_translate = QPushButton("Translate"); self.btn_translate.clicked.connect(self._translate)
        btns.addWidget(self.btn_translate); btns.addStretch()
        l.addLayout(btns)
        return w

    def _page_templates(self):
        w = QWidget(); l = QVBoxLayout(w)
        h = QLabel("🧩 Templates Manager");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(h)

        l.addWidget(QLabel("Tip: To group templates, use a prefix, e.g., 'Email - Sales' and 'Email - Support'."))

        mid = QHBoxLayout()
        self.template_list = QListWidget()
        self.template_list.setObjectName("TemplateList")
        self._refresh_template_list_safe()
        mid.addWidget(self.template_list, 2)
        right = QVBoxLayout()

        active_group = QGroupBox("Active Template")
        active_layout = QVBoxLayout(active_group)
        self.active_template_display = QLineEdit()
        self.active_template_display.setReadOnly(True)
        active_layout.addWidget(self.active_template_display)
        right.addWidget(active_group)

        right.addWidget(QLabel("Template Content Editor"))
        self.template_editor = QTextEdit();
        self.template_editor.setObjectName("TemplateEditor")
        right.addWidget(self.template_editor)
        row = QHBoxLayout()
        self.btn_new_template = QPushButton("New"); self.btn_new_template.clicked.connect(self._new_template); row.addWidget(self.btn_new_template)
        self.btn_save_template = QPushButton("Save"); self.btn_save_template.clicked.connect(self._save_template); row.addWidget(self.btn_save_template)
        self.btn_delete_template = QPushButton("Delete"); self.btn_delete_template.clicked.connect(self._delete_template); row.addWidget(self.btn_delete_template)
        self.btn_set_active_template = QPushButton("Set Active"); self.btn_set_active_template.clicked.connect(self._set_active_template); row.addWidget(self.btn_set_active_template)
        right.addLayout(row)
        mid.addLayout(right,3)
        l.addLayout(mid)
        self.template_list.itemSelectionChanged.connect(self._on_template_selected)
        self._update_active_template_display()
        return w

    def _page_settings(self):
        w = QWidget(); l = QVBoxLayout(w)
        h = QLabel("⚙️ Settings");
        h.setObjectName("PageTitle")
        h.setFont(QFont("Inter", 16, QFont.Weight.Bold)); l.addWidget(h)

        keys_group = QGroupBox("API Keys")
        g_layout = QFormLayout(keys_group)

        self.key_openai = QLineEdit(self._get_api_key("openai", use_default=False) or "");
        g_layout.addRow(QLabel("OpenAI (Paid API):"), self.key_openai)

        self.key_gemini = QLineEdit(self._get_api_key("gemini", use_default=False) or "");
        g_layout.addRow(QLabel("Gemini (Paid API):"), self.key_gemini)

        self.key_anthropic = QLineEdit(self._get_api_key("anthropic", use_default=False) or "");
        g_layout.addRow(QLabel("Anthropic (Paid API):"), self.key_anthropic)

        self.key_perplexity = QLineEdit(self._get_api_key("perplexity", use_default=False) or "");
        g_layout.addRow(QLabel("Perplexity (Paid API):"), self.key_perplexity)
        
        self.key_grok = QLineEdit(self._get_api_key("grok", use_default=False) or "");
        g_layout.addRow(QLabel("Grok (Paid API):"), self.key_grok)

        g_layout.addRow(QLabel("<i>Note: All APIs are generally paid. Some may offer a limited free tier.</i>"))

        btn_save_keys = QPushButton("Save Keys"); btn_save_keys.clicked.connect(self._save_keys)
        g_layout.addRow(btn_save_keys)
        l.addWidget(keys_group)

        theme_group = QGroupBox("Theme (live preview)")
        t_layout = QHBoxLayout(theme_group)
        self.theme_combo = QComboBox()
        self.theme_combo.setObjectName("ThemeSelectorCombo")
        self.theme_combo.addItems(list(THEME_SETS.keys())); self.theme_combo.setCurrentText(self.current_theme)
        self.theme_combo.currentTextChanged.connect(self._live_preview_theme)
        t_layout.addWidget(self.theme_combo)
        self.btn_apply_theme = QPushButton("Apply and Save"); self.btn_apply_theme.clicked.connect(self._apply_theme_confirm)
        t_layout.addWidget(self.btn_apply_theme)
        l.addWidget(theme_group)

        l.addStretch()
        return w

    # --- UI Helpers ---

    def _create_floating_card(self, title, value, color):
        card = QFrame()
        card.setFixedSize(160, 80)
        card.setObjectName("FloatingInfoCard")

        card.setStyleSheet(f"""
            QFrame#FloatingInfoCard {{
                padding: 8px;
            }}
            QFrame#FloatingInfoCard QLabel#CardTitle {{
                font-size: 9pt;
                color: #bbbbbb;
                min-height: 1.2em;
                background: transparent;
                border: none;
                box-shadow: none;
            }}
            QFrame#FloatingInfoCard QLabel#CardValue {{
                font-size: 14pt;
                font-weight: bold;
                color: {color};
                min-height: 1.2em;
                background: transparent;
                border: none;
                box-shadow: none;
            }}
        """)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)

        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        card_layout.addWidget(title_label)

        if not hasattr(self, 'card_value_labels'):
            self.card_value_labels = {}
            
        value_label = QLabel(value)
        value_label.setObjectName("CardValue")
        card_layout.addWidget(value_label)
        self.card_value_labels[(title, id(value_label))] = value_label

        card_layout.addStretch()
        return card

    def _update_floating_card(self, title, value):
        if title == "Chapters" and hasattr(self, 'book_chapter_count_card'):
            label = self.book_chapter_count_card.findChild(QLabel, "CardValue")
            if label:
                label.setText(value)

    # --- Theme Application ---
    
    def apply_theme(self, name):
        theme = THEME_SETS.get(name, THEME_SETS[DEFAULT_THEME_NAME])
        bg = theme["bg"]
        card_bg = theme["card_bg"]
        accent = theme["accent"]
        text = theme["text"]
        glass = theme["glass"]
        glow = theme["glow"]
        sidebar_bg = theme.get("sidebar_bg", card_bg)
        is_dark_theme = theme["is_dark"]

        if is_dark_theme:
            floating_border = "rgba(255, 255, 255, 0.2)"
            floating_shadow = "0 8px 25px rgba(0, 0, 0, 0.2)"
            text_on_card = text
            welcome_text = text
            welcome_quote_text = text
        else:
            floating_border = "rgba(0, 0, 0, 0.15)"
            floating_shadow = "0 8px 25px rgba(0, 0, 0, 0.1)"
            text_on_card = "#222222"
            welcome_text = "#111111"
            welcome_quote_text = "#333333"

        try:
            r, g, b = QColor(accent).red(), QColor(accent).green(), QColor(accent).blue()
            brightness = (r * 299 + g * 587 + b * 114) / 1000
            accent_text = "#000000" if brightness > 128 else "#ffffff"
        except Exception:
            accent_text = "#ffffff"

        qss = f"""
        QMainWindow {{ background: {bg}; }}
        QWidget {{
            color: {text};
            font-family: Inter, Arial;
            font-size: 10pt;
        }}
        
        QFrame#WelcomeQuoteCard {{
            background: {card_bg};
            border-radius: 16px;
            padding: 25px 35px;
            border: 1px solid {floating_border};
            box-shadow: {floating_shadow};
        }}
        QLabel#WelcomeTitle {{
            color: {welcome_text};
            background: transparent;
        }}
        QLabel#WelcomeQuote {{
            color: {welcome_quote_text};
            background: transparent;
        }}
        QLabel#WelcomeAuthor {{
            color: {welcome_quote_text};
            background: transparent;
            font-style: italic;
        }}
        QPushButton#GetStartedButton {{
            background: {accent};
            color: {accent_text};
            border: none;
            padding: 10px 14px;
            border-radius: 14px;
            font-weight: 600;
        }}
        QPushButton#GetStartedButton:hover {{
            box-shadow: 0 0 25px {glow};
        }}

        QFrame#Sidebar {{
            background: {sidebar_bg};
            border-radius: 14px;
            border: 1px solid {floating_border};
            box-shadow: {floating_shadow};
            padding-top: 10px;
        }}
        QLabel#AppTitleText {{
            color: {text};
            font: 700 14pt "Inter";
            background: transparent;
            padding-top: 2px;
            padding-left: 5px;
        }}
        
        QFrame#Sidebar QPushButton {{
            background: transparent;
            border: none;
            border-radius: 12px;
            text-align: left;
            padding: 12px 16px;
            font-weight: 500;
            color: {text};
            font-size: 11pt;
            margin: 2px 0;
        }}
        QFrame#Sidebar QPushButton:hover {{
            background: {glass};
            color: {accent};
            box-shadow: none;
        }}
        QFrame#Sidebar QPushButton[active="true"] {{
            background: {accent};
            color: {accent_text};
            font-weight: 600;
        }}

        QLabel[objectName="PageTitle"] {{
            font: 700 16pt "Inter";
            color: {text};
            padding-bottom: 4px;
            background: transparent;
            margin: 8px;
        }}

        QFrame {{
            background: transparent;
            border-radius: 14px;
        }}
        QSplitter::handle {{
            background: {glass};
            border-radius: 3px;
        }}
        QSplitter::handle:horizontal {{ width: 6px; margin: 4px 0; }}
        QSplitter::handle:vertical {{ height: 6px; margin: 0 4px; }}

        QPushButton {{
            background: {card_bg};
            border: 1px solid {floating_border};
            padding: 10px 14px;
            border-radius: 12px;
            color: {text_on_card};
            font-weight: 600;
            box-shadow: {floating_shadow};
            margin: 2px;
        }}
        QPushButton:hover {{
            box-shadow: 0 0 16px {glow};
            border-color: {accent};
        }}
        QPushButton:pressed {{
            background: {glass};
        }}
        QPushButton:focus {{
            outline: none;
            border: 1px solid {accent};
            box-shadow: 0 0 20px {glow};
        }}
        QPushButton:disabled {{
            background: {glass};
            color: #888;
            box-shadow: none;
            border: 1px solid {floating_border};
        }}

        QLineEdit, QSpinBox, QComboBox, QTextEdit, QListWidget,
        QGroupBox, QFrame#FloatingInfoCard, QScrollArea#CardScrollArea {{
            background: {card_bg};
            padding: 10px;
            border-radius: 14px;
            color: {text_on_card};
            border: 1px solid {floating_border};
            box-shadow: {floating_shadow};
            margin: 4px;
        }}
        QScrollArea#CardScrollArea {{
            padding: 0;
        }}
        QScrollArea#CardScrollArea > QWidget > QWidget {{
            background-color: {card_bg};
            padding: 10px;
        }}

        QListWidget#ChatImageList {{
            padding: 5px;
        }}
        QListWidget#ChatImageList::item {{
            padding: 4px 8px;
            border-radius: 6px;
            color: {text_on_card};
            background-color: {glass};
            margin-right: 5px;
        }}

        QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QListWidget:focus, QTextEdit:focus {{
            color: {text_on_card};
            border: 1px solid {accent};
            box-shadow: 0 0 20px {glow};
        }}

        QListWidget::item {{
            padding: 8px 10px;
            border-radius: 8px;
            color: {text_on_card};
            background-color: transparent;
        }}
        QListWidget::item:hover {{ background: {glass}; }}
        QListWidget::item:selected {{
            background: {accent};
            color: {accent_text};
        }}
        QListWidget#TaskList::item {{
            font-size: 12pt;
        }}

        QComboBox::drop-down {{
            border: none;
            margin-right: 8px;
        }}

        QComboBox QAbstractItemView {{
            background: {card_bg};
            border: 1px solid {floating_border};
            color: {text_on_card};
            selection-background-color: {accent};
            selection-color: {accent_text};
            outline: none;
            padding: 4px;
            border-radius: 10px;
            box-shadow: 0 4px 10px {floating_shadow};
        }}
        
        QGroupBox {{
            margin-top: 10px;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: top left;
            padding: 0 10px;
            margin-left: 10px;
            color: {text_on_card};
            font-weight: bold;
            background-color: transparent;
        }}

        QScrollBar:vertical {{
            background: {glass};
            border-radius: 6px;
            width: 12px;
            margin: 0;
        }}
        QScrollBar::handle:vertical {{
            background: {accent};
            border-radius: 6px;
            min-height: 25px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            background: none; border: none; height: 0;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QScrollBar:horizontal {{
            background: {glass};
            border-radius: 6px;
            height: 12px;
            margin: 0;
        }}
        QScrollBar::handle:horizontal {{
            background: {accent};
            border-radius: 6px;
            min-width: 25px;
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            background: none; border: none; width: 0;
        }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
        }}

        QMessageBox {{
            background-color: {bg};
        }}
        QMessageBox QLabel {{
            color: {text};
            font-size: 11pt;
            padding: 10px;
            background-color: transparent;
        }}
        QMessageBox QPushButton {{
            background-color: {card_bg};
            color: {text_on_card};
            border: 1px solid {floating_border};
            border-radius: 12px;
            padding: 8px 16px;
            min-width: 80px;
            box-shadow: {floating_shadow};
        }}
        QMessageBox QPushButton:hover {{
            border-color: {accent};
            box-shadow: 0 0 12px {glow};
        }}

        QCheckBox, QRadioButton {{
            color: {text};
            background-color: transparent;
            spacing: 5px;
            margin: 4px;
        }}
        QGroupBox QCheckBox, QGroupBox QRadioButton, QFrame#FloatingInfoCard QCheckBox {{
            color: {text_on_card};
        }}
        QCheckBox::indicator, QRadioButton::indicator {{
            width: 16px;
            height: 16px;
        }}
        QRadioButton::indicator::unchecked {{
            border: 2px solid {floating_border};
            border-radius: 8px;
            background-color: {card_bg};
        }}
        QRadioButton::indicator::checked {{
            border: 2px solid {accent};
            border-radius: 8px;
            background-color: {accent};
        }}
        QCheckBox::indicator::unchecked {{
            border: 2px solid {floating_border};
            border-radius: 4px;
            background-color: {card_bg};
        }}
        QCheckBox::indicator::checked {{
            border: 2px solid {accent};
            border-radius: 4px;
            background-color: {accent};
            image: none;
        }}
        QListWidget#TaskList QCheckBox::indicator::unchecked {{
            border: 2px solid {accent};
        }}

        QSlider::groove:horizontal {{
            border: 1px solid {floating_border};
            height: 8px;
            background: {glass};
            margin: 2px 0;
            border-radius: 4px;
        }}
        QSlider::handle:horizontal {{
            background: {accent};
            border: 1px solid {accent};
            width: 16px;
            margin: -4px 0;
            border-radius: 8px;
        }}

        QTabWidget::pane {{
            border: 1px solid {floating_border};
            border-top: none;
            background-color: {card_bg};
            padding: 10px;
            border-bottom-left-radius: 14px;
            border-bottom-right-radius: 14px;
        }}
        QTabWidget > QWidget > QWidget {{
            background-color: {card_bg};
        }}
        QTabBar::tab {{
            background: {glass};
            color: #bbbbbb;
            padding: 12px 18px;
            font-weight: bold;
            border-top-left-radius: 10px;
            border-top-right-radius: 10px;
            border: 1px solid {floating_border};
            border-bottom: none;
            margin-right: 4px;
            margin-top: 8px;
        }}
        QTabBar::tab:selected {{
            background: {card_bg};
            color: {accent};
        }}
        
        QScrollArea#BookScrollArea {{
            background-color: transparent;
            border: none;
            box-shadow: none;
        }}
        QScrollArea#BookScrollArea > QWidget > QWidget {{
            background-color: transparent;
        }}

        QFrame#FlashcardViewer {{
            background-color: {accent};
            border-radius: 16px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.3);
        }}
        QLabel#FlashcardLabel {{
            font-size: 16pt;
            font-weight: 500;
            color: {accent_text};
            padding: 20px;
            background: transparent;
        }}
        
        QLabel#GameStatusLabel {{
            font-size: 14pt;
            color: #888;
            padding: 20px;
        }}
        QLabel#GameTimerLabel {{
            font-size: 18pt;
            font-weight: bold;
            color: {accent};
            padding-bottom: 10px;
        }}
        QLabel#GameQuestionLabel {{
            font-size: 13pt;
            font-weight: 500;
            padding: 15px;
            min-height: 100px;
        }}
        
        QLabel#GreenResultLabel {{
            font-size: 24pt;
            font-weight: bold;
            color: {accent};
            padding: 10px;
        }}
        """

        self.current_theme_colors = theme
        self.setStyleSheet(qss)
        self.current_theme = name

    # --- Chat Page Logic ---

    def _send_chat(self):
        if self.streaming_timer and self.streaming_timer.isActive():
            self.streaming_timer.stop()
            if hasattr(self, "streaming_cursor"):
                try:
                    self.streaming_cursor.insertHtml("<br></p><br>")
                except Exception:
                    pass

        text = self.chat_input.toPlainText().strip()
        if not text and not self.chat_image_paths:
            QMessageBox.warning(self, "Input Required", "Please type a message or attach images.")
            return

        self._animate_nav_button_click(self.send_button)

        self.model_queue = []
        for group_name, combo in self.model_combos.items():
            model_name = combo.currentText()
            if model_name != "--- Select Model ---":
                self.model_queue.append(model_name)

        if not self.model_queue:
            QMessageBox.warning(self, "Model Required", "Please select at least one model.")
            return

        selected_templates_content = []
        if hasattr(self, "template_quick_list"):
            for i in range(self.template_quick_list.count()):
                item = self.template_quick_list.item(i)
                if item.isSelected() and item.text() != "No Template":
                    template_content = self.templates.get(item.text(), "")
                    if template_content:
                        selected_templates_content.append(template_content)

        self.template_text = "\n\n".join(selected_templates_content)
        self.display_prompt = text
        self.full_prompt = text
        if self.template_text:
            self.full_prompt += f"\n\n--- INSTRUCTIONS FROM TEMPLATES ---\n{self.template_text}"
        
        if not self.full_prompt and self.chat_image_paths:
            self.full_prompt = "Analyze these images."
            self.display_prompt = "(Image analysis)"

        self.current_chat_images = list(self.chat_image_paths)
        self.chat_image_paths.clear()
        self._refresh_chat_image_list()

        self.send_button.setEnabled(False)
        self.chat_input.setEnabled(False)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        user_color = self.current_theme_colors.get("user_text", "#e0e0e0")
        escaped_text = self.display_prompt.replace('<', '&lt;').replace('>', '&gt;').replace('\n', '<br>')
        
        image_notification = ""
        if self.current_chat_images:
            image_notification = f"<br><i>(Attached {len(self.current_chat_images)} image(s))</i>"

        self.chat_output.insertHtml(f"<br><p style='color:{user_color};'><b>You ({ts}):</b><br>{escaped_text}{image_notification}</p><br>")
        self.chat_output.verticalScrollBar().setValue(self.chat_output.verticalScrollBar().maximum())

        self.chat_input.clear()
        self._set_thinking(True, f"Starting queue... {len(self.model_queue)} model(s).")
        self._run_next_model_from_queue()

    def _run_next_model_from_queue(self):
        if not self.model_queue:
            self._set_thinking(False)
            self.send_button.setEnabled(True)
            self.chat_input.setEnabled(True)
            self.current_chat_images = []
            return

        model = self.model_queue.pop(0)
        self._set_thinking(True, f"Querying {model}...")

        messages = []
        image_paths = self.current_chat_images

        mindset_instruction = ""
        preset = self.ai_mindset_preset_combo.currentText()
        custom = self.ai_mindset_custom_input.text().strip()

        if custom:
            mindset_instruction = custom
        elif preset != "Neutral":
            mindset_instruction = f"Your persona for this response must be: {preset}."

        mindset_instruction += "\n\n[System Note: Please respond in English unless otherwise specified in the prompt.]"

        messages.append({"role": "system", "content": mindset_instruction})

        history_limit = 10
        if self.always_remember_checkbox.isChecked():
            relevant_history = [e for e in self.chat_memory if e.get("type") == "model_reply"]
            relevant_history = relevant_history[-(history_limit):]
            
            for entry in relevant_history:
                prompt_to_use = entry.get("full_prompt", entry.get("prompt"))
                messages.append({"role": "user", "content": prompt_to_use})
                messages.append({"role": "model", "content": entry["response"]})
        
        messages.append({"role": "user", "content": self.full_prompt})

        remember = self.always_remember_checkbox.isChecked()

        if remember:
            self._save_memory_entry(
                type="user_prompt",
                model_list=self.model_queue, 
                display_prompt=self.display_prompt, 
                full_prompt=self.full_prompt,
                image_paths=image_paths
            )

        threading.Thread(target=self._call_model_api, args=(model, messages, self.display_prompt, self.full_prompt, remember, image_paths), daemon=True).start()


    def _call_model_api(self, model, messages, display_prompt, full_prompt, remember, image_paths):
        try:
            text = ""
            model_id = ""
            api_to_use = ""

            if model == "OpenAI GPT-4o": model_id = "gpt-4o"; api_to_use = "openai"
            elif model == "OpenAI GPT-4o-mini": model_id = "gpt-4o-mini"; api_to_use = "openai"
            elif model == "OpenAI GPT-4 Turbo": model_id = "gpt-4-turbo-preview"; api_to_use = "openai"
            elif model == "OpenAI GPT-3.5 Turbo": model_id = "gpt-3.5-turbo"; api_to_use = "openai"

            elif model == "Gemini 2.5 Pro": model_id = "gemini-2.5-pro-preview-09-2025"; api_to_use = "gemini"
            elif model == "Gemini 2.5 Flash": model_id = "gemini-2.5-flash-preview-09-2025"; api_to_use = "gemini"
            elif model == "Gemini 2.5 Flash Lite": model_id = "gemini-2.5-flash-lite-preview-09-2025"; api_to_use = "gemini"
            elif model == "Gemini 2.0 Flash": model_id = "gemini-2.0-flash-preview-09-2025"; api_to_use = "gemini"
            elif model == "Gemini 1.5 Pro": model_id = "gemini-1.5-pro-latest"; api_to_use = "gemini"
            elif model == "Gemini 1.5 Flash": model_id = "gemini-1.5-flash-latest"; api_to_use = "gemini"
            elif model == "Gemini 1.0 Pro": model_id = "gemini-1.0-pro"; api_to_use = "gemini"

            elif model == "Claude Opus 4.1": model_id = "claude-3-opus-20240229"; api_to_use = "anthropic"
            elif model == "Claude Sonnet 4": model_id = "claude-3-sonnet-20240229"; api_to_use = "anthropic"
            elif model == "Claude Haiku 3.5": model_id = "claude-3-haiku-20240307"; api_to_use = "anthropic"
            elif model == "Claude 3 Opus": model_id = "claude-3-opus-20240229"; api_to_use = "anthropic"
            elif model == "Claude 3 Sonnet": model_id = "claude-3-sonnet-20240229"; api_to_use = "anthropic"
            elif model == "Claude 3 Haiku": model_id = "claude-3-haiku-20240307"; api_to_use = "anthropic"

            elif model == "Sonar Huge 128k (Online)": model_id = "llama-3.1-sonar-huge-128k-online"; api_to_use = "perplexity"
            elif model == "Sonar Large 128k (Online)": model_id = "llama-3.1-sonar-large-128k-online"; api_to_use = "perplexity"
            elif model == "Sonar Small 128k (Online)": model_id = "llama-3.1-sonar-small-128k-online"; api_to_use = "perplexity"
            elif model == "Sonar Deep Research": model_id = "sonar-deep-research"; api_to_use = "perplexity"
            elif model == "Sonar Reasoning Pro": model_id = "sonar-reasoning-pro"; api_to_use = "perplexity"
            elif model == "Sonar Reasoning": model_id = "sonar-reasoning"; api_to_use = "perplexity"
            elif model == "Sonar Pro": model_id = "sonar-pro"; api_to_use = "perplexity"
            elif model == "Sonar Large Chat": model_id = "llama-3.1-sonar-large-128k-chat"; api_to_use = "perplexity"
            elif model == "Sonar Small Chat": model_id = "llama-3.1-sonar-small-128k-chat"; api_to_use = "perplexity"

            elif model == "Llama 3.1 405B": model_id = "llama-3.1-405b-instruct"; api_to_use = "perplexity"
            elif model == "Llama 3.1 70B": model_id = "llama-3.1-70b-instruct"; api_to_use = "perplexity"
            elif model == "Llama 3.1 8B": model_id = "llama-3.1-8b-instruct"; api_to_use = "perplexity"
            elif model == "Mixtral 8x7B Instruct": model_id = "mixtral-8x7b-instruct"; api_to_use = "perplexity"
            elif model == "Mistral 7B Instruct": model_id = "mistral-7b-instruct"; api_to_use = "perplexity"
            elif model == "Code Llama 34B": model_id = "codellama-34b-instruct"; api_to_use = "perplexity"
            
            elif model == "Grok 4": model_id = "grok-4"; api_to_use = "grok"
            elif model == "Grok 3": model_id = "grok-3"; api_to_use = "grok"
            elif model == "Grok 3 Mini": model_id = "grok-3-mini"; api_to_use = "grok"
            
            else:
                text = f"[{model} mock reply] Echo: {display_prompt[:400]}"
                api_to_use = "mock"

            openai_messages = []
            for msg in messages:
                role = msg["role"]
                if role == "model":
                    role = "assistant"
                openai_messages.append({"role": role, "content": msg["content"]})
            
            if (api_to_use == "openai") and image_paths:
                last_msg_content = openai_messages[-1]["content"]
                if isinstance(last_msg_content, str):
                    new_content_parts = [{"type": "text", "text": last_msg_content}]
                    for img_path in image_paths:
                        try:
                            pil_img = Image.open(img_path)
                            b64_data = pil_to_base64(pil_img.convert("RGB"), "JPEG")
                            new_content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_data}"}})
                        except Exception as e:
                            print(f"Could not process image {img_path} for OpenAI: {e}")
                    openai_messages[-1]["content"] = new_content_parts

            gemini_contents = []
            system_instruction = None
            for msg in messages:
                if msg["role"] == "system":
                    system_instruction = {"parts": [{"text": msg["content"]}]}
                    continue
                gemini_contents.append({
                    "role": "user" if msg["role"] == "user" else "model",
                    "parts": [{"text": msg["content"]}]
                })

            if (api_to_use == "gemini") and image_paths:
                user_parts = gemini_contents[-1]["parts"]
                for img_path in image_paths:
                    try:
                        pil_img = Image.open(img_path)
                        b64_data = pil_to_base64(pil_img.convert("RGB"), "JPEG")
                        user_parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_data}})
                    except Exception as e:
                        print(f"Could not process image {img_path} for Gemini: {e}")

            claude_messages = []
            claude_system_prompt = None
            for msg in messages:
                if msg["role"] == "system":
                    claude_system_prompt = msg["content"]
                    continue
                claude_messages.append({
                    "role": "user" if msg["role"] == "user" else "assistant",
                    "content": msg["content"]
                })
            
            if api_to_use == "openai":
                if OpenAI is None:
                    raise ImportError("OpenAI library is not installed.")
                key = self._get_api_key("openai")
                if not key or "your-default" in key:
                    text = "[OpenAI key missing. Please set it in Settings.]"
                else:
                    client = OpenAI(api_key=key)
                    resp = client.chat.completions.create(model=model_id, messages=openai_messages)
                    text = getattr(resp.choices[0].message, "content", None) or str(resp)

            elif api_to_use == "gemini":
                key = self._get_api_key("gemini")
                if not key or "your-default" in key:
                    text = "[Gemini key missing. Please set it in Settings.]"
                else:
                    api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={key}"
                    payload = {"contents": gemini_contents, "generationConfig": {"responseMimeType": "text/plain"}}
                    if system_instruction:
                        payload["systemInstruction"] = system_instruction
                    headers = {"Content-Type": "application/json"}
                    resp = requests.post(api_url, json=payload, headers=headers, timeout=60)
                    if resp.status_code != 200:
                        raise Exception(f"API Error {resp.status_code}: {resp.text}")
                    result = resp.json()
                    text = result["candidates"][0]["content"]["parts"][0]["text"]

            elif api_to_use == "anthropic":
                key = self._get_api_key("anthropic")
                if not key or "your-default" in key:
                    text = "[Anthropic key missing. Please set it in Settings.]"
                else:
                    api_url = "https://api.anthropic.com/v1/messages"
                    payload = {"model": model_id, "max_tokens": 4096, "messages": claude_messages}
                    if claude_system_prompt:
                        payload["system"] = claude_system_prompt
                    headers = {"x-api-key": key, "content-type": "application/json", "anthropic-version": "2023-06-01"}
                    resp = requests.post(api_url, json=payload, headers=headers, timeout=60)
                    if resp.status_code != 200:
                        raise Exception(f"API Error {resp.status_code}: {resp.text}")
                    result = resp.json()
                    text = result["content"][0]["text"]

            elif api_to_use == "perplexity":
                key = self._get_api_key("perplexity")
                if not key or "your-default" in key:
                    text = "[Perplexity key missing. Please set it in Settings.]"
                else:
                    api_url = "https://api.perplexity.ai/chat/completions"
                    payload = {"model": model_id, "messages": openai_messages}
                    headers = {"Authorization": f"Bearer {key}", "content-type": "application/json"}
                    resp = requests.post(api_url, json=payload, headers=headers, timeout=60)
                    if resp.status_code != 200:
                        raise Exception(f"API Error {resp.status_code}: {resp.text}")
                    result = resp.json()
                    text = result["choices"][0]["message"]["content"]

            elif api_to_use == "grok":
                if OpenAI is None:
                    raise ImportError("OpenAI library is not installed (required for Grok API interface).")
                key = self._get_api_key("grok")
                if not key or "your-default" in key:
                    text = "[Grok key missing. Please set it in Settings.]"
                else:
                    client = OpenAI(api_key=key, base_url="https://api.x.ai/v1")
                    resp = client.chat.completions.create(model=model_id, messages=openai_messages)
                    text = getattr(resp.choices[0].message, "content", None) or str(resp)

            elif api_to_use == "mock":
                pass

            if remember:
                self._save_memory_entry(
                    type="model_reply",
                    model=model,
                    display_prompt=display_prompt,
                    full_prompt=full_prompt,
                    response=text
                )
            signals.chat_reply.emit(model, text)
        except Exception as e:
            signals.chat_reply.emit(model, f"[API error: {e}]\n{traceback.format_exc()}")

    def _get_color_for_model(self, model_name):
        try:
            hash_val = sum(ord(c) for c in model_name)
            base_color_name = self.current_theme_colors.get("ai_text", "#00bcd4")
            base_color = QColor(base_color_name)
            
            if base_color.saturation() < 20:
                colors = ["#00bcd4", "#8e78ff", "#ff78c0", "#30e0a0", "#ffc107", "#00e5ff"]
                return colors[hash_val % len(colors)]

            hue = (base_color.hue() + (hash_val % 10) * 30) % 360
            sat = min(255, base_color.saturation() + 20)
            val = max(150, base_color.value())
            new_color = QColor.fromHsv(hue, sat, val)
            return new_color.name()
        except Exception:
            return self.current_theme_colors.get("ai_text", "#00bcd4")

    def _on_chat_reply(self, model_name, text):
        self._set_thinking(False)

        self.streaming_words = text.split()
        if not self.streaming_words:
            self._run_next_model_from_queue()
            return

        ai_color = self._get_color_for_model(model_name)
        self.chat_output.insertHtml(f"<p style='color:{ai_color};'><b>{model_name}:</b><br>")
        self.streaming_cursor = self.chat_output.textCursor()

        self.streaming_timer = QTimer(self)
        self.streaming_timer.setInterval(35)
        self.streaming_timer.timeout.connect(self._stream_word)
        self.streaming_timer.start()

    def _stream_word(self):
        if not hasattr(self, "streaming_words") or not self.streaming_words:
            if self.streaming_timer:
                self.streaming_timer.stop()
            if hasattr(self, "streaming_cursor") and self.streaming_cursor:
                try:
                    self.streaming_cursor.insertHtml("<br></p><br>")
                    self.chat_output.verticalScrollBar().setValue(self.chat_output.verticalScrollBar().maximum())
                except Exception as e:
                    print(f"Error finalizing stream: {e}")
            self._run_next_model_from_queue()
            return

        try:
            word = self.streaming_words.pop(0)
            escaped_word = word.replace('<', '&lt;').replace('>', '&gt;')
            self.streaming_cursor.insertText(escaped_word + " ")
            self.chat_output.verticalScrollBar().setValue(self.chat_output.verticalScrollBar().maximum())
        except Exception:
            if self.streaming_timer:
                self.streaming_timer.stop()

    def _attach_chat_images(self):
        max_images = 20
        remaining_slots = max_images - len(self.chat_image_paths)
        if remaining_slots <= 0:
            QMessageBox.warning(self, "Image Limit", f"You have already attached the maximum of {max_images} images.")
            return

        paths, _ = QFileDialog.getOpenFileNames(self, "Open images", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not paths:
            return

        added_count = 0
        for path in paths:
            if len(self.chat_image_paths) >= max_images:
                QMessageBox.warning(self, "Image Limit", f"Reached {max_images} image limit. Some images were not added.")
                break
            if path not in self.chat_image_paths:
                self.chat_image_paths.append(path)
                added_count += 1
        
        if added_count > 0:
            self._refresh_chat_image_list()

    def _clear_chat_images(self):
        self.chat_image_paths.clear()
        self._refresh_chat_image_list()

    def _refresh_chat_image_list(self):
        self.chat_image_list.clear()
        if not self.chat_image_paths:
            self.chat_image_list.hide()
            return
        
        for path in self.chat_image_paths:
            item = QListWidgetItem(os.path.basename(path))
            item.setToolTip(path)
            self.chat_image_list.addItem(item)
        
        self.chat_image_list.show()

    # --- Chat Memory Logic ---

    def _save_memory_entry(self, **kwargs):
        entry = {"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        entry.update(kwargs)
        
        self.chat_memory.append(entry)
        while len(self.chat_memory) > 500:
            self.chat_memory.pop(0)
        save_json(CHAT_MEMORY_FILE, self.chat_memory)
        self._refresh_memory_list()

    def _refresh_memory_list(self):
        if hasattr(self, "memory_list"):
            self.memory_list.clear()
            relevant_history = self.chat_memory[-100:] 
            for e in reversed(relevant_history):
                entry_type = e.get("type", "unknown")
                timestamp = e.get("timestamp", "")
                
                if entry_type == "user_prompt":
                    prompt_to_show = e.get("display_prompt", e.get("prompt", ""))[:60].replace("\n", " ")
                    text = f"[USER] {prompt_to_show}..."
                    it = QListWidgetItem(f"{timestamp} — {text}")
                    it.setData(Qt.ItemDataRole.UserRole, (timestamp, "user_prompt"))
                    self.memory_list.addItem(it)
                
                elif entry_type == "model_reply":
                    model = e.get("model", "AI")
                    response_to_show = e.get("response", "")[:60].replace("\n", " ")
                    text = f"[{model}] {response_to_show}..."
                    it = QListWidgetItem(f"{timestamp} — {text}")
                    it.setData(Qt.ItemDataRole.UserRole, (timestamp, "model_reply"))
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsSelectable) 
                    self.memory_list.addItem(it)

    def _regenerate_last(self):
        if not self.always_remember_checkbox.isChecked():
            QMessageBox.warning(self, "Memory Off", "Cannot regenerate when 'Always Remember History' is off.")
            return

        user_prompts = [e for e in self.chat_memory if e.get("type") == "user_prompt"]
        if not user_prompts:
            QMessageBox.information(self, "No memory", "No previous message to regenerate.")
            return

        last_prompt_entry = user_prompts[-1]
        
        self.display_prompt = last_prompt_entry.get("display_prompt")
        self.full_prompt = last_prompt_entry.get("full_prompt")
        image_paths_for_regen = last_prompt_entry.get("image_paths", [])
        
        self.model_queue = []
        for group_name, combo in self.model_combos.items():
            model_name = combo.currentText()
            if model_name != "--- Select Model ---":
                self.model_queue.append(model_name)

        if not self.model_queue:
            QMessageBox.warning(self, "Model Required", "Please select at least one model to run the regeneration.")
            return
        
        self.current_chat_images = image_paths_for_regen
        self.chat_image_paths = list(image_paths_for_regen)
        self._refresh_chat_image_list()
            
        self._set_thinking(True)
        self.send_button.setEnabled(False)
        self.chat_input.setEnabled(False)

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_color = self.current_theme_colors.get("user_text", "#e0e0e0")
        escaped_text = self.display_prompt.replace('<', '&lt;').replace('>', '&gt;').replace('\n', '<br>')
        
        image_notification = ""
        if self.current_chat_images:
            image_notification = f"<br><i>(Attached {len(self.current_chat_images)} image(s))</i>"

        self.chat_output.insertHtml(f"<br><p style='color:{user_color};'><b>You (Regen) ({ts}):</b><br>{escaped_text}{image_notification}</p><br>")
        self.chat_output.verticalScrollBar().setValue(self.chat_output.verticalScrollBar().maximum())

        self._set_thinking(True, f"Starting queue... {len(self.model_queue)} model(s).")
        self._run_next_model_from_queue()

    def _clear_memory(self):
        ok = QMessageBox.question(self, "Confirm", "Clear all saved conversation memory?")
        if ok == QMessageBox.StandardButton.Yes:
            self.chat_memory = []
            save_json(CHAT_MEMORY_FILE, self.chat_memory)
            self._refresh_memory_list()
            self.chat_output.clear()
            self.current_chat_images = []
            self.chat_image_paths.clear()
            self._refresh_chat_image_list()
            QMessageBox.information(self, "Cleared", "Chat memory cleared.")

    def _load_selected_memory(self):
        selected_items = self.memory_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "Select", "Select a USER prompt entry first.")
            return

        data = selected_items[0].data(Qt.ItemDataRole.UserRole)
        
        if not isinstance(data, tuple) or len(data) != 2:
            QMessageBox.warning(self, "Error", "Old memory format. Please clear memory.")
            return

        timestamp, entry_type = data

        if entry_type != "user_prompt":
             QMessageBox.warning(self, "Select", "Please select a USER prompt to load.")
             return
        
        found_entry = None
        for entry in self.chat_memory:
            if entry.get("type") == "user_prompt" and entry["timestamp"] == timestamp:
                found_entry = entry
                break

        if found_entry:
            prompt_to_load = found_entry.get("display_prompt", "")
            self.chat_input.setPlainText(prompt_to_load)
            
            image_paths_to_load = found_entry.get("image_paths", [])
            self.chat_image_paths = list(image_paths_to_load)
            self._refresh_chat_image_list()
        else:
            QMessageBox.warning(self, "Error", "Could not find selected memory entry.")

    # --- Thinking Animation ---
    
    def _set_thinking(self, thinking, base_text=None):
        if not hasattr(self, "thinking_label"):
            return
            
        if thinking:
            if base_text:
                self.thinking_label.start(base_text)
            else:
                self.thinking_label.start()
        else:
            self.thinking_label.stop()

    # --- Translator Logic ---

    def _translate(self):
        txt = self.trans_in.toPlainText().strip()
        if not txt:
            QMessageBox.warning(self, "Input", "Please type text to translate.")
            return
        src = self.from_lang.currentText()
        dest = self.to_lang.currentText()
        src_code = "auto" if src.lower()=="auto" else self._lang_to_code(src)
        dest_code = self._lang_to_code(dest)
        self.trans_out.setPlainText("Translating...")
        threading.Thread(target=self._translate_thread, args=(txt, src_code, dest_code), daemon=True).start()

    def _translate_thread(self, text, src, dest):
        try:
            t = GoogleTranslator(source=src, target=dest).translate(text)
            signals.translate_done.emit(t)
        except Exception as e:
            signals.translate_done.emit(f"[Translate error: {e}]")

    def _on_translate_done(self, text):
        self.trans_out.setPlainText(text)

    def _lang_to_code(self, name):
        mapping = {
            "english":"en","hindi":"hi","french":"fr","german":"de","spanish":"es",
            "chinese (simplified)":"zh-CN","japanese":"ja","russian":"ru","bengali":"bn",
            "arabic":"ar","portuguese":"pt","italian":"it","korean":"ko","auto":"auto"
        }
        return mapping.get(name.lower(), "en")

    # --- Book Maker Logic ---

    def _book_add_chapter(self):
        title = self.book_chapter_input.text().strip()
        if not title:
            QMessageBox.warning(self, "Input Error", "Please enter a chapter title.")
            return
        item = QListWidgetItem(title)
        self.book_chapter_list.addItem(item)
        self.book_chapter_input.clear()
        self._update_floating_card("Chapters", str(self.book_chapter_list.count()))

    def _book_remove_chapter(self):
        selected_items = self.book_chapter_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "Selection Error", "Please select a chapter to remove.")
            return
        for item in selected_items:
            self.book_chapter_list.takeItem(self.book_chapter_list.row(item))
        self._update_floating_card("Chapters", str(self.book_chapter_list.count()))

    def _book_generate_ai(self):
        if OpenAI is None:
            QMessageBox.critical(self, "Error", "OpenAI library not found. Cannot generate book.")
            return
        key = self._get_api_key("openai")
        if not key or "your-default" in key:
            QMessageBox.warning(self, "API Key Missing", "OpenAI key is missing. Please set it in Settings.")
            return

        self.book_gen_status.setText("Generating...")
        self.book_generate_btn.setEnabled(False)
        self.book_save_pdf_btn.setEnabled(False)

        book_data = {
            "title": self.book_title_input.text(),
            "author": self.book_author_input.text(),
            "preface": self.book_preface_input.toPlainText(),
            "intro": self.book_intro_input.toPlainText(),
            "chapters": [self.book_chapter_list.item(i).text() for i in range(self.book_chapter_list.count())],
            "conclusion": self.book_conclusion_input.toPlainText(),
            "difficulty": self.book_difficulty_combo.currentText(),
            "style": self.book_style_combo.currentText(),
            "custom_instructions": self.book_custom_instructions.toPlainText().strip()
        }
        threading.Thread(target=self._call_book_api, args=(key, book_data), daemon=True).start()

    def _call_book_api(self, key, data):
        try:
            if OpenAI is None:
                raise ImportError("OpenAI library is not installed.")
            client = OpenAI(api_key=key)
            prompt = f"""
            You are a professional author. Your task is to write a complete book based on the following specifications.
            The response MUST be in Markdown format, with '#' for the title, '##' for chapter headings, and '###' for sub-sections.
            Use '---' on its own line to indicate a new page break.
            *** IMPORTANT: The entire book must be written in English. ***
            SPECIFICATIONS:
            - Book Title: {data['title']}
            - Author: {data['author']}
            - Difficulty Level: {data['difficulty']}
            - Writing Style: {data['style']}
            """
            if data['custom_instructions']:
                prompt += f"\n- Custom Instructions: {data['custom_instructions']}\n"
            prompt += "STRUCTURE:\n"
            prompt += "1.  **Title Page**: Generate a professional title page with Title and Author.\n"
            prompt += f"2.  **Preface**: Write a preface. If user provided one, use it as a base: \"{data['preface']}\"\n"
            prompt += f"3.  **Introduction**: Write the introduction. If user provided one, use it as a base: \"{data['intro']}\"\n"
            prompt += "4.  **Chapters**: Write content for the following chapters.\n"
            if data['chapters']:
                prompt += f"{chr(10).join([f'    - Chapter {i+1}: {title}' for i, title in enumerate(data['chapters'])])}\n"
            else:
                prompt += "    - (No chapters provided. Please generate 3-5 relevant chapters based on the title.)\n"
            prompt += f"5.  **Conclusion**: Write the conclusion. If user provided one, use it as a base: \"{data['conclusion']}\"\n"
            prompt += "\nINSTRUCTIONS:\n"
            prompt += "- Write comprehensive, high-quality content for each section.\n"
            prompt += "- Ensure the tone matches the requested difficulty, style, and custom instructions.\n"
            prompt += "- Format the entire output as a single, continuous Markdown document.\n"
            prompt += "- Use page breaks '---' appropriately (e.g., before each new chapter).\n\nBEGIN BOOK:\n"
            
            resp = client.chat.completions.create(model="gpt-4o-mini", messages=[{"role":"user","content":prompt}])
            text = getattr(resp.choices[0].message, "content", None) or str(resp)
            signals.book_gen_done.emit(text)
        except Exception as e:
            signals.book_gen_done.emit(f"[BOOK GENERATION ERROR: {e}]")

    def _on_book_gen_done(self, text):
        self.book_content_editor.setMarkdown(text)
        self.book_gen_status.setText("Generation Complete")
        self.book_generate_btn.setEnabled(True)
        self.book_save_pdf_btn.setEnabled(True)

    def _save_book_pdf(self):
        if SimpleDocTemplate is None:
            QMessageBox.critical(self, "Error", "ReportLab library not found. Cannot save PDF.")
            return
        text = self.book_content_editor.toPlainText()
        if not text:
            QMessageBox.warning(self, "Error", "No content to save.")
            return
        title = self.book_title_input.text()
        path, _ = QFileDialog.getSaveFileName(self, "Save Book as PDF", f"{title}.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            doc = SimpleDocTemplate(path, pagesize=A4, topMargin=2*cm, bottomMargin=2*cm, leftMargin=2*cm, rightMargin=2*cm)
            story = []
            title_style = ParagraphStyle(name='TitleStyle', fontSize=32, alignment=TA_CENTER, spaceAfter=20, fontName='Helvetica-Bold', textColor=colors.HexColor("#1A2642"))
            author_style = ParagraphStyle(name='AuthorStyle', fontSize=16, alignment=TA_CENTER, spaceAfter=40, fontName='Helvetica-Oblique', textColor=colors.HexColor("#555555"))
            h1_style = ParagraphStyle(name='H1', fontSize=20, fontName='Helvetica-Bold', spaceBefore=20, spaceAfter=10, textColor=colors.HexColor("#1F1F32"), borderPadding=4, borderBottomWidth=1, borderBottomColor=colors.HexColor("#1F1F32"))
            h2_style = ParagraphStyle(name='H2', fontSize=16, fontName='Helvetica-Bold', spaceBefore=10, spaceAfter=5, textColor=colors.HexColor("#20314e"))
            h3_style = ParagraphStyle(name='H3', fontSize=14, fontName='Helvetica-Bold', spaceBefore=5, textColor=colors.HexColor("#2C3E50"))
            body_style = ParagraphStyle(name='Body', fontSize=10, alignment=TA_JUSTIFY, spaceAfter=5, leading=14, fontName='Helvetica')
            lines = text.split('\n')
            for line in lines:
                line_stripped = line.strip()
                if not line_stripped:
                    story.append(Spacer(1, 0.2*cm))
                    continue
                if line_stripped.startswith("# "):
                    story.append(Paragraph(line_stripped[2:], title_style))
                elif line_stripped.startswith("## "):
                    story.append(Paragraph(line_stripped[3:], h1_style))
                elif line_stripped.startswith("### "):
                    story.append(Paragraph(line_stripped[4:], h2_style))
                elif line_stripped.startswith("#### "):
                    story.append(Paragraph(line_stripped[5:], h3_style))
                elif line_stripped.startswith("---"):
                    story.append(PageBreak())
                elif line_stripped.startswith("*By "):
                    story.append(Paragraph(line_stripped, author_style))
                else:
                    story.append(Paragraph(line.replace('<', '&lt;').replace('>', '&gt;'), body_style))
            doc.build(story, onFirstPage=self._add_page_numbers, onLaterPages=self._add_page_numbers)
            QMessageBox.information(self, "Success", f"Book saved successfully to {path}")
        except Exception as e:
            QMessageBox.critical(self, "PDF Error", f"Failed to generate PDF: {e}\n{traceback.format_exc()}")

    def _add_page_numbers(self, canvas, doc):
        canvas.saveState()
        page_num = canvas.getPageNumber()
        if page_num > 1:
            canvas.setFont('Helvetica', 9)
            canvas.drawRightString(doc.width + doc.leftMargin, 1.5 * cm, f"Page {page_num - 1}")
        canvas.restoreState()

    # --- Question Maker Logic ---

    def _generate_questions(self):
        model_name = self.q_model_combo.currentText()
        api_to_use, model_id = self._get_model_api_tuple(model_name)
        
        key = self._get_api_key(api_to_use)
        if not key or "your-default" in key:
            QMessageBox.warning(self, "API Key Missing", f"{api_to_use.capitalize()} key is missing. Please set it in Settings.")
            return

        topic = self.q_topic_input.text().strip()
        if not topic:
            QMessageBox.warning(self, "Input Error", "Please enter a topic.")
            return
            
        q_type = self.q_type_combo.currentText()
        difficulty = self.q_diff_combo.currentText()
        count = self.q_count_spin.value()
        context = self.q_time_input.text().strip()
        
        prompt = f"""
        You are a question generation AI. Generate {count} questions for a quiz.
        Topic: {topic}
        Question Type: {q_type}
        Difficulty: {difficulty}
        """
        if context:
            prompt += f"\nContext/Time Period: {context}"
            
        prompt += "\n\nFormat the output clearly. For Multiple Choice, provide the question, 4 options (A, B, C, D), and the correct answer (e.g., 'Answer: C'). For other types, provide the question and the correct answer."
        prompt += "\n\n*** IMPORTANT: Respond *only* with the list of questions and answers. Do not add any preamble or conclusion. ***"
        
        self.q_gen_status.setText(f"Generating {count} questions...")
        self.q_btn_generate.setEnabled(False)
        
        messages = [{"role": "system", "content": "You are a helpful quiz generation assistant."}, {"role": "user", "content": prompt}]
        
        threading.Thread(target=self._call_generic_api_for_text, 
                         args=(api_to_use, model_id, key, messages, signals.questions_gen_done, "questions"), 
                         daemon=True).start()

    def _on_questions_gen_done(self, result_list):
        self.q_btn_generate.setEnabled(True)
        if not result_list or isinstance(result_list[0], tuple):
             text = result_list[0][1]
             self.q_gen_status.setText("Error generating questions.")
        else:
            text = result_list[0]
            self.q_gen_status.setText("Generation complete!")
            
        self.q_results_output.setPlainText(text)

    # --- EduGames Logic ---
    
    def _game_start(self):
        if self.quiz_game_state["timer"]:
            self.quiz_game_state["timer"].stop()
            
        model_name = self.game_model_combo.currentText()
        api_to_use, model_id = self._get_model_api_tuple(model_name)
        key = self._get_api_key(api_to_use)
        
        if not key or "your-default" in key:
            QMessageBox.warning(self, "API Key Missing", f"{api_to_use.capitalize()} key is missing. Please set it in Settings.")
            return
            
        topic = self.game_topic_input.text().strip()
        if not topic:
            QMessageBox.warning(self, "Input Error", "Please enter a topic.")
            return
            
        difficulty = self.game_diff_combo.currentText()
        count = self.game_q_count_spin.value()
        self.quiz_game_state["time_per_q"] = self.game_time_spin.value()

        self.game_status_label.setText(f"Generating {count} questions on '{topic}'...")
        self.game_btn_start.setEnabled(False)
        self.game_question_label.setText("")
        self.game_answer_groupbox.hide()
        self.game_btn_submit.hide()
        self.game_score_label.setText("0")
        self.quiz_game_state["score"] = 0
        self.quiz_game_state["current_q"] = 0

        prompt = f"""
        Generate {count} multiple-choice questions for a quiz game.
        Topic: {topic}
        Difficulty: {difficulty}
        
        *** IMPORTANT ***
        Respond ONLY with a valid JSON list. Do not include any other text.
        Each item in the list must be a JSON object with these exact keys:
        - "question": The question text.
        - "options": A list of 4 strings (potential answers).
        - "answer_index": The 0-based index (0, 1, 2, or 3) of the correct answer in the "options" list.
        
        Example:
        [
          {{
            "question": "What is the capital of France?",
            "options": ["London", "Berlin", "Paris", "Madrid"],
            "answer_index": 2
          }},
          {{
            "question": "What is 2 + 2?",
            "options": ["3", "4", "5", "6"],
            "answer_index": 1
          }}
        ]
        """
        
        messages = [{"role": "system", "content": "You are a JSON-only quiz generation API."}, {"role": "user", "content": prompt}]
        
        threading.Thread(target=self._call_generic_api_for_text, 
                         args=(api_to_use, model_id, key, messages, signals.game_questions_done, "game_questions"), 
                         daemon=True).start()

    def _on_game_questions_done(self, result_list):
        self.game_btn_start.setEnabled(True)
        if not result_list or isinstance(result_list[0], tuple):
            text = result_list[0][1]
            self.game_status_label.setText("Error generating questions. Please try again.")
            QMessageBox.critical(self, "Game Error", f"Failed to get questions from AI:\n{text}")
            return
            
        raw_text = result_list[0]
        try:
            clean_text = raw_text.strip().replace("```json", "").replace("```", "").strip()
            questions = json.loads(clean_text)
            
            if not isinstance(questions, list) or not all("question" in q and "options" in q and "answer_index" in q for q in questions):
                raise Exception("Invalid JSON structure.")
                
            self.quiz_game_state["questions"] = questions
            self.game_status_label.setText(f"Game started! {len(questions)} questions.")
            self._game_next_question()
            
        except Exception as e:
            self.game_status_label.setText("Error parsing questions. Try again.")
            QMessageBox.critical(self, "Game Error", f"Failed to parse questions from AI. Error: {e}\n\nAI Response:\n{raw_text}")

    def _game_next_question(self):
        if self.quiz_game_state["timer"]:
            self.quiz_game_state["timer"].stop()

        q_idx = self.quiz_game_state["current_q"]
        questions = self.quiz_game_state["questions"]
        
        if q_idx >= len(questions):
            self._game_end()
            return

        q_data = questions[q_idx]
        self.game_question_label.setText(f"<b>Q {q_idx + 1}:</b> {q_data['question']}")
        
        for i, rb in enumerate(self.game_radio_group):
            rb.setText(q_data['options'][i])
            rb.setAutoExclusive(False)
            rb.setChecked(False)
            rb.setAutoExclusive(True)
            rb.setEnabled(True)
            rb.setStyleSheet("")
            
        self.game_answer_groupbox.show()
        self.game_btn_submit.show()
        self.game_btn_submit.setEnabled(True)
        
        self.quiz_game_state["time_left"] = self.quiz_game_state["time_per_q"]
        self.game_timer_label.setText(f"Time: {self.quiz_game_state['time_left']}")
        self.quiz_game_state["timer"] = QTimer(self)
        self.quiz_game_state["timer"].setInterval(1000)
        self.quiz_game_state["timer"].timeout.connect(self._game_timer_tick)
        self.quiz_game_state["timer"].start()
        
    def _game_timer_tick(self):
        self.quiz_game_state["time_left"] -= 1
        self.game_timer_label.setText(f"Time: {self.quiz_game_state['time_left']}")
        
        if self.quiz_game_state["time_left"] <= 0:
            self.quiz_game_state["timer"].stop()
            self.game_status_label.setText("Time's up!")
            self._game_show_answer(None)

    def _game_submit_answer(self):
        if self.quiz_game_state["timer"]:
            self.quiz_game_state["timer"].stop()
            
        selected_index = -1
        for i, rb in enumerate(self.game_radio_group):
            if rb.isChecked():
                selected_index = i
                break
                
        if selected_index == -1:
            QMessageBox.warning(self, "No Answer", "Please select an answer.")
            self.quiz_game_state["timer"].start()
            return
            
        self._game_show_answer(selected_index)

    def _game_show_answer(self, selected_index):
        self.game_btn_submit.setEnabled(False)
        for rb in self.game_radio_group:
            rb.setEnabled(False)

        q_data = self.quiz_game_state["questions"][self.quiz_game_state["current_q"]]
        correct_index = q_data["answer_index"]
        
        correct_style = "color: white; background-color: #2ECC71; border-radius: 5px; padding: 5px;"
        wrong_style = "color: white; background-color: #E74C3C; border-radius: 5px; padding: 5px;"
        
        if selected_index == correct_index:
            self.quiz_game_state["score"] += 1
            self.game_score_label.setText(str(self.quiz_game_state["score"]))
            self.game_status_label.setText("Correct!")
            self.game_radio_group[correct_index].setStyleSheet(correct_style)
        else:
            self.game_status_label.setText("Wrong!")
            self.game_radio_group[correct_index].setStyleSheet(correct_style)
            if selected_index is not None and selected_index != -1:
                self.game_radio_group[selected_index].setStyleSheet(wrong_style)

        self.quiz_game_state["current_q"] += 1
        QTimer.singleShot(2000, self._game_next_question)

    def _game_end(self):
        self.game_question_label.setText("")
        self.game_answer_groupbox.hide()
        self.game_btn_submit.hide()
        self.game_timer_label.setText("Time: --")
        
        score = self.quiz_game_state["score"]
        total = len(self.quiz_game_state["questions"])
        self.game_status_label.setText(f"Game Over! Final Score: {score} / {total}")
        
        if score > self.game_scores.get("quiz_high_score", 0):
            self.game_scores["quiz_high_score"] = score
            self.game_highscore_label.setText(str(score))
            save_json(GAME_SCORES_FILE, self.game_scores)
            self.game_status_label.setText(f"Game Over! New High Score: {score} / {total}")

    # --- Task Automation Logic ---
    
    def _load_tasks(self):
        self.task_list.clear()
        self.tasks = load_json(TASKS_FILE, [])
        for task in self.tasks:
            item = QListWidgetItem(task["text"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if task["done"] else Qt.CheckState.Unchecked)
            self.task_list.addItem(item)
            
    def _save_tasks(self):
        self.tasks = []
        for i in range(self.task_list.count()):
            item = self.task_list.item(i)
            self.tasks.append({
                "text": item.text(),
                "done": item.checkState() == Qt.CheckState.Checked
            })
        save_json(TASKS_FILE, self.tasks)
            
    def _task_add(self):
        text = self.task_input.text().strip()
        if text:
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.task_list.addItem(item)
            self.task_input.clear()
            self._save_tasks()

    def _task_remove_completed(self):
        items_to_remove = []
        for i in range(self.task_list.count()):
            if self.task_list.item(i).checkState() == Qt.CheckState.Checked:
                items_to_remove.append(i)
        
        for i in reversed(items_to_remove):
            self.task_list.takeItem(i)
        self._save_tasks()
        
    def _task_clear_all(self):
        ok = QMessageBox.question(self, "Confirm", "Are you sure you want to clear all tasks?")
        if ok == QMessageBox.StandardButton.Yes:
            self.task_list.clear()
            self._save_tasks()
            
    # --- Green Tech Logic ---
    
    def _green_calculate(self):
        factors = {
            "car_km": 0.00017,
            "flight_hr": 0.09,
            "electric_kwh": 0.0004,
            "diet": {
                "Vegan": 1.0,
                "Vegetarian": 1.2,
                "Low Meat": 1.7,
                "Medium Meat": 2.2,
                "High Meat": 3.0
            },
            "waste_kg": 0.0006
        }
        
        try:
            car_total = self.green_car_spin.value() * 52 * factors["car_km"]
            flight_total = self.green_flights_spin.value() * factors["flight_hr"]
            electric_total = self.green_electric_spin.value() * 12 * factors["electric_kwh"]
            diet_total = factors["diet"][self.green_diet_combo.currentText()]
            waste_total = self.green_waste_spin.value() * 12 * factors["waste_kg"]
            
            total_footprint = car_total + flight_total + electric_total + diet_total + waste_total
            
            self.green_result_label.setText(f"{total_footprint:.1f} tonnes CO2e / year")
            self.green_result_group.show()
            
        except Exception as e:
            QMessageBox.critical(self, "Calculation Error", f"An error occurred: {e}")
            
    # --- Flashcard Logic ---
    
    def _load_flashcards(self):
        self.flashcards = load_json(FLASHCARDS_FILE, [])
        self.flashcard_list.clear()
        for i, card in enumerate(self.flashcards):
            item = QListWidgetItem(f"{i+1}. {card['front']}")
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.flashcard_list.addItem(item)
        self._flashcard_update_viewer(0)
            
    def _save_flashcards(self):
        save_json(FLASHCARDS_FILE, self.flashcards)
        self._load_flashcards()
        
    def _flashcard_add(self):
        front = self.flashcard_front_input.text().strip()
        back = self.flashcard_back_input.toPlainText().strip()
        if not front or not back:
            QMessageBox.warning(self, "Input Error", "Both Front and Back fields are required.")
            return
        self.flashcards.append({"front": front, "back": back})
        self.flashcard_front_input.clear()
        self.flashcard_back_input.clear()
        self._save_flashcards()
        self.flashcard_list.setCurrentRow(len(self.flashcards) - 1)
        
    def _flashcard_save(self):
        item = self.flashcard_list.currentItem()
        if not item:
            QMessageBox.warning(self, "Selection Error", "Select a card to save.")
            return
        
        idx = item.data(Qt.ItemDataRole.UserRole)
        front = self.flashcard_front_input.text().strip()
        back = self.flashcard_back_input.toPlainText().strip()
        if not front or not back:
            QMessageBox.warning(self, "Input Error", "Both Front and Back fields are required.")
            return
            
        self.flashcards[idx] = {"front": front, "back": back}
        self._save_flashcards()
        self.flashcard_list.setCurrentRow(idx)
        
    def _flashcard_delete(self):
        item = self.flashcard_list.currentItem()
        if not item:
            QMessageBox.warning(self, "Selection Error", "Select a card to delete.")
            return
            
        ok = QMessageBox.question(self, "Confirm", "Delete this flashcard?")
        if ok == QMessageBox.StandardButton.Yes:
            idx = item.data(Qt.ItemDataRole.UserRole)
            self.flashcards.pop(idx)
            self._save_flashcards()
            self.flashcard_front_input.clear()
            self.flashcard_back_input.clear()
    
    def _on_flashcard_selected(self, item):
        idx = item.data(Qt.ItemDataRole.UserRole)
        card = self.flashcards[idx]
        self.flashcard_front_input.setText(card["front"])
        self.flashcard_back_input.setPlainText(card["back"])
        self._flashcard_update_viewer(idx, show_front=True)
        
    def _flashcard_update_viewer(self, index, show_front=True):
        if not self.flashcards:
            self.flashcard_index = 0
            self.flashcard_label.setText("Your deck is empty. Add some cards!")
            self.flashcard_viewer.setProperty("isFront", True)
            return

        if index < 0: index = len(self.flashcards) - 1
        if index >= len(self.flashcards): index = 0
        
        self.flashcard_index = index
        card = self.flashcards[index]
        
        if show_front:
            self.flashcard_label.setText(card["front"])
            self.flashcard_viewer.setProperty("isFront", True)
        else:
            self.flashcard_label.setText(card["back"])
            self.flashcard_viewer.setProperty("isFront", False)
            
        is_front = self.flashcard_viewer.property("isFront")
        accent = self.current_theme_colors['accent']
        text = self.current_theme_colors.get("text", "#e0e0e0")
        card_bg = self.current_theme_colors['card_bg']
        accent_text = "#000" if QColor(accent).lightness() > 128 else "#FFF"
        
        if is_front:
            self.flashcard_viewer.setStyleSheet(f"QFrame#FlashcardViewer {{ background-color: {accent}; }} QLabel#FlashcardLabel {{ color: {accent_text}; }}")
        else:
            self.flashcard_viewer.setStyleSheet(f"QFrame#FlashcardViewer {{ background-color: {card_bg}; }} QLabel#FlashcardLabel {{ color: {text}; }}")
        
    def _flashcard_flip(self):
        if not self.flashcards: return
        is_front = self.flashcard_viewer.property("isFront")
        self._flashcard_update_viewer(self.flashcard_index, show_front=not is_front)
        
    def _flashcard_prev(self):
        self._flashcard_update_viewer(self.flashcard_index - 1, show_front=True)
        
    def _flashcard_next(self):
        self._flashcard_update_viewer(self.flashcard_index + 1, show_front=True)
        
    # --- Generic AI Call Helper ---

    def _get_model_api_tuple(self, model_name):
        if "OpenAI" in model_name:
            model_id = model_name.split("OpenAI ")[1].lower().replace(" ", "-")
            if model_id == "gpt-4-turbo": model_id = "gpt-4-turbo-preview"
            return "openai", model_id
        if "Gemini" in model_name:
            model_id = model_name.split("Gemini ")[1].lower().replace(" ", "-")
            if "2.5-pro" in model_id: model_id = "gemini-2.5-pro-preview-09-2025"
            if "2.5-flash" in model_id and "lite" not in model_id: model_id = "gemini-2.5-flash-preview-09-2025"
            if "2.5-flash-lite" in model_id: model_id = "gemini-2.5-flash-lite-preview-09-2025"
            if "1.5-pro" in model_id: model_id = "gemini-1.5-pro-latest"
            if "1.5-flash" in model_id: model_id = "gemini-1.5-flash-latest"
            return "gemini", model_id
        if "Claude" in model_name:
            if "Opus 4.1" in model_name or "3 Opus" in model_name: model_id = "claude-3-opus-20240229"
            elif "Sonnet 4" in model_name or "3 Sonnet" in model_name: model_id = "claude-3-sonnet-20240229"
            elif "Haiku 3.5" in model_name or "3 Haiku" in model_name: model_id = "claude-3-haiku-20240307"
            else: model_id = "claude-3-haiku-20240307"
            return "anthropic", model_id
        return "gemini", "gemini-2.5-flash-preview-09-2025"

    def _call_generic_api_for_text(self, api_to_use, model_id, key, messages, signal_to_emit, signal_id):
        try:
            text = ""
            if api_to_use == "openai":
                if OpenAI is None: raise ImportError("OpenAI lib not found")
                client = OpenAI(api_key=key)
                resp = client.chat.completions.create(model=model_id, messages=messages)
                text = getattr(resp.choices[0].message, "content", None) or str(resp)
            
            elif api_to_use == "gemini":
                api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={key}"
                gemini_contents = []
                system_instruction = None
                for msg in messages:
                    if msg["role"] == "system":
                        system_instruction = {"parts": [{"text": msg["content"]}]}
                        continue
                    gemini_contents.append({
                        "role": "user" if msg["role"] == "user" else "model",
                        "parts": [{"text": msg["content"]}]
                    })
                payload = {"contents": gemini_contents, "generationConfig": {"responseMimeType": "text/plain"}}
                if "json" in messages[-1]["content"].lower():
                    payload["generationConfig"]["responseMimeType"] = "application/json"
                    
                if system_instruction:
                    payload["systemInstruction"] = system_instruction
                headers = {"Content-Type": "application/json"}
                resp = requests.post(api_url, json=payload, headers=headers, timeout=60)
                if resp.status_code != 200:
                    raise Exception(f"API Error {resp.status_code}: {resp.text}")
                result = resp.json()
                text = result["candidates"][0]["content"]["parts"][0]["text"]

            elif api_to_use == "anthropic":
                api_url = "https://api.anthropic.com/v1/messages"
                claude_messages = []
                claude_system_prompt = None
                for msg in messages:
                    if msg["role"] == "system":
                        claude_system_prompt = msg["content"]
                        continue
                    claude_messages.append({
                        "role": "user" if msg["role"] == "user" else "assistant",
                        "content": msg["content"]
                    })
                payload = {"model": model_id, "max_tokens": 4096, "messages": claude_messages}
                if claude_system_prompt:
                    payload["system"] = claude_system_prompt
                headers = {"x-api-key": key, "content-type": "application/json", "anthropic-version": "2023-06-01"}
                resp = requests.post(api_url, json=payload, headers=headers, timeout=60)
                if resp.status_code != 200:
                    raise Exception(f"API Error {resp.status_code}: {resp.text}")
                result = resp.json()
                text = result["content"][0]["text"]
            
            signal_to_emit.emit([text, signal_id])
            
        except Exception as e:
            signal_to_emit.emit([("error", f"[{api_to_use.upper()} ERROR] {e}"), signal_id])


    # --- Settings & Template Logic ---

    def _refresh_template_list_safe(self):
        if hasattr(self, "template_list") and self.template_list is not None:
            self.template_list.clear()
            for name in self.templates.keys():
                self.template_list.addItem(name)

    def _refresh_templates_quick(self):
        items = list(self.templates.keys())
        if not items:
            items = ["No Template"]
            self.templates["No Template"] = ""
            save_json(TEMPLATES_FILE, self.templates)

        if hasattr(self, "template_quick_list") and self.template_quick_list is not None:
            self.template_quick_list.blockSignals(True)
            self.template_quick_list.clear()
            for item_text in items:
                item = QListWidgetItem(item_text)
                self.template_quick_list.addItem(item)
            active = self.prefs.get("active_template", "No Template")
            if active in items:
                for i in range(self.template_quick_list.count()):
                    if self.template_quick_list.item(i).text() == active:
                        self.template_quick_list.item(i).setSelected(True)
                        break
            self.template_quick_list.blockSignals(False)
        self._refresh_template_list_safe()

    def _update_active_template_display(self):
        if hasattr(self, 'active_template_display'):
            self.active_template_display.setText(self.prefs.get("active_template", "No Template"))

    def _new_template(self):
        name, ok = QInputDialog.getText(self, "Template name", "Enter template name:")
        if not ok or not name.strip(): return
        if name in self.templates:
            QMessageBox.warning(self, "Exists", "Template with that name exists.")
            return
        self.templates[name] = ""
        save_json(TEMPLATES_FILE, self.templates)
        self._refresh_templates_quick()
        QMessageBox.information(self, "Created", f"Template '{name}' created. Edit content on the right and Save.")

    def _save_template(self):
        sel = self.template_list.currentItem()
        if not sel:
            QMessageBox.warning(self, "Select", "Select template to save.")
            return
        name = sel.text()
        content = self.template_editor.toPlainText()
        self.templates[name] = content
        save_json(TEMPLATES_FILE, self.templates)
        QMessageBox.information(self, "Saved", f"Template '{name}' saved.")
        self._refresh_templates_quick()

    def _delete_template(self):
        sel = self.template_list.currentItem()
        if not sel:
            QMessageBox.warning(self, "Select", "Select template to delete.")
            return
        name = sel.text()
        if name == "No Template":
            QMessageBox.warning(self, "Protected", "Cannot delete 'No Template'.")
            return
        ok = QMessageBox.question(self, "Confirm", f"Delete template '{name}'? This cannot be undone.")
        if ok == QMessageBox.StandardButton.Yes:
            self.templates.pop(name, None)
            if self.prefs['active_template'] == name:
                self.prefs['active_template'] = 'No Template'
                save_json(PREF_FILE, self.prefs)
            save_json(TEMPLATES_FILE, self.templates)
            self._refresh_templates_quick()
            self.template_editor.clear()
            self._update_active_template_display()
            QMessageBox.information(self, "Deleted", f"Template '{name}' deleted.")

    def _set_active_template(self):
        sel = self.template_list.currentItem()
        if not sel:
            QMessageBox.warning(self, "Select", "Select template to set active.")
            return
        name = sel.text()
        self.prefs['active_template'] = name
        save_json(PREF_FILE, self.prefs)
        if hasattr(self, 'template_quick_list'):
            self.template_quick_list.blockSignals(True)
            for i in range(self.template_quick_list.count()):
                item = self.template_quick_list.item(i)
                item.setSelected(item.text() == name)
            self.template_quick_list.blockSignals(False)
        self._update_active_template_display()
        QMessageBox.information(self, "Active Template", f"'{name}' set as active.")

    def _on_template_selected(self):
        sel = self.template_list.currentItem()
        if sel:
            name = sel.text()
            self.template_editor.setPlainText(self.templates.get(name, ""))

    def _get_api_key(self, name, use_default=True):
        saved_key = self.saved_keys.get(name, "")
        if use_default and not saved_key:
            if self.prefs.get("use_default_keys", True):
                return DEFAULT_KEYS.get(name, "")
            else:
                return ""
        if use_default and self.prefs.get("use_default_keys", True):
            return saved_key or DEFAULT_KEYS.get(name, "")
        else:
            return saved_key

    def _save_keys(self):
        data = {
            "openai": self.key_openai.text().strip(),
            "gemini": self.key_gemini.text().strip(),
            "anthropic": self.key_anthropic.text().strip(),
            "perplexity": self.key_perplexity.text().strip(),
            "grok": self.key_grok.text().strip()
        }
        save_json(API_KEY_FILE, data)
        self.saved_keys = data
        QMessageBox.information(self, "Saved", "API keys saved locally.")

    def _toggle_remember_default(self, state):
        val = bool(state)
        self.remember_messages = val
        self.prefs['remember_messages'] = val
        save_json(PREF_FILE, self.prefs)
        if hasattr(self, 'always_remember_checkbox') and self.always_remember_checkbox.isChecked() != val:
            self.always_remember_checkbox.setChecked(val)

    def _on_mindset_preset_changed(self, text):
        self.prefs['ai_mindset_preset'] = text
        self.ai_mindset_preset = text
        save_json(PREF_FILE, self.prefs)

    def _on_mindset_custom_changed(self, text):
        self.prefs['ai_mindset_custom'] = text
        self.ai_mindset_custom = text
        save_json(PREF_FILE, self.prefs)

    def _live_preview_theme(self, name):
        self.apply_theme(name)

    def _apply_theme_confirm(self):
        name = self.theme_combo.currentText()
        self.prefs['theme'] = name
        save_json(PREF_FILE, self.prefs)
        self.current_theme = name
        self.current_theme_colors = THEME_SETS[name]
        QMessageBox.information(self, "Saved", f"Theme '{name}' saved.")

    # --- Event Handlers ---

    def closeEvent(self, event):
        if self.streaming_timer and self.streaming_timer.isActive():
            self.streaming_timer.stop()
        if hasattr(self, "thinking_label") and self.thinking_label.timer.isActive():
            self.thinking_label.stop()
        if self.quiz_game_state.get("timer") and self.quiz_game_state["timer"].isActive():
            self.quiz_game_state["timer"].stop()
        
        self._save_tasks()
        self._save_flashcards()
        
        event.accept()

# --- Application Runner ---

class Runnable(QEvent):
    EVENT_TYPE = QEvent.Type(QEvent.registerEventType())
    def __init__(self, fn):
        super().__init__(Runnable.EVENT_TYPE)
        self.fn = fn
    def execute(self):
        try:
            self.fn()
        except Exception:
            pass

class CustomApplication(QApplication):
    def eventFilter(self, obj, event):
        if isinstance(event, Runnable):
            event.execute()
            return True
        return super().eventFilter(obj, event)

def main():
    app = CustomApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Inter", 10))
    app.installEventFilter(app)

    win = SarkarGPTPro()
    win.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
