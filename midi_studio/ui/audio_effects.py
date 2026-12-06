"""Configuration-only acoustic effects editor; no native audio calls."""
import json
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLabel,
    QComboBox, QCheckBox, QDoubleSpinBox, QScrollArea, QWidget,
    QDialogButtonBox, QPushButton, QMessageBox)
from midi_studio.playback.ladspa_config import EffectsConfig, RANGES, ORDER
from midi_studio.playback.fluid_ladspa import PLUGINS, discover

KEY = "audioEffects/configurationV1"
NAMES = {"dc":"DC offset removal", "hp20":"High-pass filter", "eq":"Parametric equalizer",
         "sc4":"Stereo compressor", "fast":"Fast Lookahead Limiter", "tap_limiter":"TAP Scaling Limiter",
         "gverb":"GVerb", "plate":"Plate reverberation", "tap_reverb":"TAP Reverberator"}

# Conservative starting points, not acoustically qualified factory profiles.
FACTORY_PRESETS = {
    "Standard synthesis": EffectsConfig(),
    "Intimate recital (Plate)": EffectsConfig((), "plate", (("plate", "Reverb time", 1.2),), .35),
    "Chamber ensemble (GVerb)": EffectsConfig((), "gverb", (("gverb", "Roomsize (m)", 15), ("gverb", "Reverb time (s)", 1.8)), .55),
    "Concert hall (GVerb)": EffectsConfig((), "gverb", (), .75),
    "Cathedral (GVerb)": EffectsConfig((), "gverb", (("gverb", "Roomsize (m)", 50), ("gverb", "Reverb time (s)", 5.5)), .85),
    "Peak protection only": EffectsConfig(("fast",)),
    "Gentle tonal correction": EffectsConfig(("hp20", "eq")),
}

# Independent preset domains; None is the UI's Custom selection, not a preset.
REVERB_PROFILES = {"Native settings": EffectsConfig(), **{
    name: c for name, c in FACTORY_PRESETS.items() if c.reverb}}
INSERT_PROFILES = {"No processing": EffectsConfig(), **{
    name: c for name, c in FACTORY_PRESETS.items() if c.chain}}

def reverb_part(c):
    return EffectsConfig((), c.reverb, tuple(x for x in c.controls if x[0] == c.reverb), c.return_gain if c.reverb else 1.0)

def insert_part(c):
    return EffectsConfig(c.chain, None, tuple(x for x in c.controls if x[0] in c.chain))

def merge_parts(reverb, inserts):
    r, i = reverb_part(reverb), insert_part(inserts)
    return EffectsConfig(i.chain, r.reverb, i.controls + r.controls, r.return_gain)

def matching_profile(c, profiles, part):
    # Compare effective controls, not explicit vs implicit defaults or tuple order.
    c = part(c)
    def identity(v):
        return (v.chain, v.reverb, v.return_gain, v.resolved(192000))
    return next((name for name, v in profiles.items() if identity(part(v)) == identity(c)), None)

def load_config(settings):
    raw = settings.value(KEY, "")
    return EffectsConfig.from_dict(json.loads(raw)) if raw else EffectsConfig()

def save_config(settings, config):
    settings.setValue(KEY, json.dumps(config.to_dict(), allow_nan=False))
    settings.sync()
    if settings.status() != QSettings.Status.NoError:
        raise OSError(f"Could not save audio effects settings: {settings.status().name}; location: {settings.fileName()}")

class AudioEffectsDialog(QDialog):
    def __init__(self, parent=None, settings=None, domain=None, sample_rate=44100):
        super().__init__(parent)
        self.settings = settings if settings is not None else QSettings("midi_studio", "midi_studio")
        if domain not in (None, "reverb", "insert"):
            raise ValueError("Unknown effects domain")
        self.domain = domain
        self.sample_rate = sample_rate
        self.original = EffectsConfig()
        self.setWindowTitle({None: "Audio Effects — Configuration", "reverb": "Alternative reverberation", "insert": "LADSPA Effects"}[domain])
        self.resize(560, 520)
        self.paths = discover()
        layout = QVBoxLayout(self)
        notice = QLabel("Saved effects apply to live playback while stopped. Offline rendering is unchanged. Alternative reverb replaces native reverb. Native returns may bypass LADSPA limiting.")
        notice.setWordWrap(True)
        layout.addWidget(notice)
        self.processing_preset = QComboBox()
        self.processing_preset.addItem("Custom", None)
        for name in INSERT_PROFILES:
            self.processing_preset.addItem(name, name)
        if domain == "insert":
            layout.addWidget(QLabel("Processing preset"))
            layout.addWidget(self.processing_preset)
        else:
            self.processing_preset.hide()
        self.status = QLabel(); self.status.setWordWrap(True); layout.addWidget(self.status)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); layout.addWidget(scroll)
        page = QWidget(); scroll.setWidget(page); form = QFormLayout(page)
        self.reverb = QComboBox(); self.reverb.addItem("No LADSPA reverb (native settings unchanged)", None)
        for k in ("gverb", "plate", "tap_reverb"):
            self.reverb.addItem(self.label(k), k)
        form.addRow("Alternative reverb", self.reverb)
        self.return_gain = QDoubleSpinBox(); self.return_gain.setRange(0,1); self.return_gain.setDecimals(3); self.return_gain.setSingleStep(.05)
        form.addRow("Wet return (linear)", self.return_gain)
        self.checks = {}
        for k in ORDER[:-2]:
            self.checks[k] = QCheckBox(self.label(k)); form.addRow(self.checks[k])
        self.limiter = QComboBox(); self.limiter.addItem("None", None)
        for k in ORDER[-2:]: self.limiter.addItem(self.label(k), k)
        form.addRow("Limiter", self.limiter)
        self.fields = {}; self.rows = {}
        for k, ports in RANGES.items():
            for port, (low, high) in ports.items():
                w = QDoubleSpinBox(); w.setDecimals(0 if port == "Reverb Type" else 3)
                w.setRange(low,high); w.setSingleStep(1 if port == "Reverb Type" else .1)
                label = QLabel(NAMES[k] + " — " + port)
                form.addRow(label,w); self.fields[k,port] = w; self.rows[k,port] = label
        self.form = form
        self.reverb.currentIndexChanged.connect(self.refresh)
        self.limiter.currentIndexChanged.connect(self.refresh)
        for w in self.checks.values(): w.toggled.connect(self.refresh)
        reset = QPushButton("Restore standard synthesis" if domain is None else "Reset this section"); reset.clicked.connect(lambda: self.populate(EffectsConfig())); layout.addWidget(reset)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
        self.processing_preset.activated.connect(self.apply_processing_preset)
        for widget in (*self.checks.values(), self.limiter, *self.fields.values()):
            signal = widget.toggled if isinstance(widget, QCheckBox) else (widget.currentIndexChanged if isinstance(widget, QComboBox) else widget.valueChanged)
            signal.connect(lambda *_: self.processing_preset.setCurrentIndex(0))
        try:
            self.original = load_config(self.settings)
            self.populate(self.original)
        except (ValueError, TypeError, KeyError) as exc:
            self.populate(EffectsConfig())
            QMessageBox.warning(self,"Invalid saved configuration",f"{exc}. Saved data is unchanged until you explicitly save.")

    def apply_processing_preset(self, *_):
        name = self.processing_preset.currentData()
        if self.domain == "insert" and name in INSERT_PROFILES:
            self.populate(merge_parts(self.original, INSERT_PROFILES[name]))

    def label(self,k):
        return NAMES[k] + (" (library not found)" if not self.paths.get(k) else "")

    def active(self):
        return tuple(k for k in ORDER if (k in self.checks and self.checks[k].isChecked()) or k == self.limiter.currentData())

    def populate(self,c):
        self.reverb.setCurrentIndex(self.reverb.findData(c.reverb))
        self.limiter.setCurrentIndex(self.limiter.findData(next((k for k in ORDER[-2:] if k in c.chain),None)))
        for k,w in self.checks.items(): w.setChecked(k in c.chain)
        values={(k,p):v for k,p,v in c.controls}
        for (k,p),w in self.fields.items():
            default=dict(PLUGINS[k].controls)[p]
            if k=="eq" and "gain" in p and k not in c.chain: default=0
            w.setValue(values.get((k,p),default))
        self.return_gain.setValue(c.return_gain); self.refresh()
        if self.domain == "insert":
            match = matching_profile(c, INSERT_PROFILES, insert_part)
            self.processing_preset.setCurrentIndex(self.processing_preset.findData(match))

    def refresh(self,*args):
        selected=(*self.active(),self.reverb.currentData())
        if self.domain == "reverb":
            selected = (self.reverb.currentData(),)
        elif self.domain == "insert":
            selected = self.active()
        for widget in (self.reverb, self.return_gain):
            visible = self.domain != "insert"
            widget.setVisible(visible)
            self.form.labelForField(widget).setVisible(visible)
        for widget in self.checks.values():
            widget.setVisible(self.domain != "reverb")
        self.limiter.setVisible(self.domain != "reverb")
        self.form.labelForField(self.limiter).setVisible(self.domain != "reverb")
        for key,w in self.fields.items():
            visible=key[0] in selected
            w.setVisible(visible); self.rows[key].setVisible(visible)
        self.return_gain.setEnabled(self.reverb.currentData() is not None)
        missing=[NAMES[k] for k in selected if k and not self.paths.get(k)]
        self.status.setText("Libraries not found: " + ", ".join(missing) if missing else "Selected libraries found on disk (loadability not checked).")

    def configuration(self):
        chain=self.active(); reverb=self.reverb.currentData()
        controls=tuple((k,p,w.value()) for (k,p),w in self.fields.items() if k in (*chain,reverb))
        if self.domain == "reverb":
            edited = EffectsConfig((), reverb, tuple(x for x in controls if x[0] == reverb), self.return_gain.value() if reverb else 1.0)
            return merge_parts(edited, self.original)
        if self.domain == "insert":
            edited = EffectsConfig(chain, None, tuple(x for x in controls if x[0] in chain))
            return merge_parts(self.original, edited)
        return EffectsConfig(chain,reverb,controls,self.return_gain.value())

    def save(self):
        try:
            config = self.configuration()
            if self.domain is not None:
                config.resolved(self.sample_rate)
                missing = [k for k in (*config.chain, config.reverb) if k and not self.paths.get(k)]
                if missing:
                    raise ValueError("Missing plugin libraries: " + ", ".join(missing))
            save_config(self.settings,config)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Cannot save effects",str(exc)); return
        self.accept()
