import sys
import types
import unittest
from unittest.mock import patch

from engine.translator import TextTranslator


class _FakeTranslation:
    def translate(self, text: str) -> str:
        return f"ja:{text}"


class _FakeLanguage:
    def __init__(self, code: str, translations=None):
        self.code = code
        self._translations = translations or {}

    def get_translation(self, target_lang):
        return self._translations.get(target_lang.code)


class _FakePackage:
    def __init__(self, from_code: str, to_code: str):
        self.from_code = from_code
        self.to_code = to_code

    def download(self):
        return "fake-package-path"


class TestArgosDynamicPairResolution(unittest.TestCase):
    def test_dynamic_package_install_for_non_en_zh_pair(self):
        state = {"installed": False}

        def update_package_index():
            return None

        def get_available_packages():
            return [_FakePackage("en", "ja")]

        def install_from_path(_path):
            state["installed"] = True

        def get_installed_languages():
            if not state["installed"]:
                return [_FakeLanguage("en"), _FakeLanguage("ja")]
            translation = _FakeTranslation()
            source = _FakeLanguage("en", translations={"ja": translation})
            target = _FakeLanguage("ja")
            return [source, target]

        argos_root = types.ModuleType("argostranslate")
        argos_package = types.ModuleType("argostranslate.package")
        argos_translate = types.ModuleType("argostranslate.translate")

        argos_package.update_package_index = update_package_index
        argos_package.get_available_packages = get_available_packages
        argos_package.install_from_path = install_from_path
        argos_translate.get_installed_languages = get_installed_languages

        argos_root.package = argos_package
        argos_root.translate = argos_translate

        with patch.dict(
            sys.modules,
            {
                "argostranslate": argos_root,
                "argostranslate.package": argos_package,
                "argostranslate.translate": argos_translate,
            },
        ):
            with patch.object(TextTranslator, "_init_engine", lambda self, engine: setattr(self, "_engine_name", engine)):
                translator = TextTranslator(engine="google", target_lang="日本語", source_lang="en")
            translator._source_lang_code = "en"
            translator._argos_target = "ja"
            translation = translator._resolve_argos_translation()

        self.assertTrue(state["installed"])
        self.assertEqual(translation.translate("hello"), "ja:hello")


if __name__ == "__main__":
    unittest.main()

