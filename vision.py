"""模板匹配视觉层（移植自原版 find_template / find_all_templates）。

与原版差异：截图即页面视口图像（deviceScaleFactor=1），匹配坐标＝页面 CSS 像素，
可直接用于 CDP 点击，无需原版 game_window 屏幕原点偏移。
"""

import os

import cv2
import numpy as np


class TemplateMatcher:
    def __init__(self, template_dir="templates", threshold=0.8):
        self.template_dir = template_dir
        self.threshold = threshold
        self.cache = {}
        self._preload()

    def _preload(self):
        if not os.path.isdir(self.template_dir):
            return
        for filename in os.listdir(self.template_dir):
            if filename.lower().endswith((".png", ".jpg", ".jpeg")):
                path = os.path.join(self.template_dir, filename)
                img = cv2.imread(path)
                if img is not None:
                    self.cache[filename] = img

    def _get_template(self, name):
        if name in self.cache:
            return self.cache[name]
        path = os.path.join(self.template_dir, name)
        img = cv2.imread(path)
        if img is not None:
            self.cache[name] = img
        return img

    def find(self, img, name, threshold=None):
        """在截图 img(BGR) 中找单个模板，返回中心坐标 (x, y) 或 None。"""
        template = self._get_template(name)
        if template is None or img is None:
            return None
        th, tw = template.shape[:2]
        ih, iw = img.shape[:2]
        if th > ih or tw > iw:
            return None
        thr = self.threshold if threshold is None else threshold
        result = cv2.matchTemplate(img, template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)
        if max_val >= thr:
            return (max_loc[0] + tw // 2, max_loc[1] + th // 2)
        return None

    def find_all(self, img, name, threshold=None):
        """找所有匹配位置，返回中心坐标列表。"""
        template = self._get_template(name)
        if template is None or img is None:
            return []
        th, tw = template.shape[:2]
        ih, iw = img.shape[:2]
        if th > ih or tw > iw:
            return []
        thr = self.threshold if threshold is None else threshold
        result = cv2.matchTemplate(img, template, cv2.TM_CCOEFF_NORMED)
        locations = np.where(result >= thr)
        return [(pt[0] + tw // 2, pt[1] + th // 2)
                for pt in zip(*locations[::-1])]

    def find_multi(self, img, names, threshold=None):
        """按顺序尝试多个模板名，返回第一个命中的中心坐标。"""
        for name in names:
            pos = self.find(img, name, threshold)
            if pos is not None:
                return pos
        return None

    def best_score(self, img, name):
        """返回某模板的最佳匹配分数（调试阈值用）。"""
        template = self._get_template(name)
        if template is None or img is None:
            return 0.0
        th, tw = template.shape[:2]
        ih, iw = img.shape[:2]
        if th > ih or tw > iw:
            return 0.0
        result = cv2.matchTemplate(img, template, cv2.TM_CCOEFF_NORMED)
        return float(cv2.minMaxLoc(result)[1])
