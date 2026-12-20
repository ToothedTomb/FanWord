"""Resizable inline image widget for the FanWord editor."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gtk

# Smallest image width in page pixels at 100% zoom.
MIN_IMAGE_WIDTH = 24.0


class ResizableImage(Gtk.Overlay):
    """An inline image with a selection frame and a drag handle.

    The widget always keeps the original pixbuf untouched for high quality
    exports.  Resizing only changes ``base_width`` (pixels at 100% zoom); the
    displayed size is obtained by multiplying by the editor zoom so images
    scale together with the page.
    """

    def __init__(
        self,
        editor,
        anchor,
        pixbuf,
        width: float,
        zoom: float = 1.0,
        max_width: float = 600.0,
    ) -> None:
        super().__init__()
        self.editor = editor
        self.anchor = anchor
        self.pixbuf = pixbuf
        self.natural_width = max(1, int(pixbuf.get_width()))
        self.natural_height = max(1, int(pixbuf.get_height()))
        self._texture = Gdk.Texture.new_for_pixbuf(pixbuf)
        self._zoom = max(0.05, float(zoom))
        self._max_base_width = max(MIN_IMAGE_WIDTH, float(max_width))
        # Requested width in page pixels at 100% zoom. Display is clamped to
        # the current page width without destroying the requested size, so
        # entering focus mode or resizing the window does not permanently
        # shrink an image.
        self._base_width = max(MIN_IMAGE_WIDTH, float(width))
        self._selected = False
        self._dragging = False
        self._drag_start_width = self._base_width
        self._display_width = 1
        self._display_height = 1

        self.add_css_class("fw-image")
        self.add_css_class("fw-image-widget")
        self.set_tooltip_text(
            "Click to select · Drag the corner handle to resize · "
            "Double-click for exact size · Right-click for options"
        )

        self.picture = Gtk.Picture.new_for_paintable(self._texture)
        self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.picture.set_can_shrink(True)
        self.set_child(self.picture)

        self.frame = Gtk.Box()
        self.frame.add_css_class("fw-image-frame")
        self.frame.set_can_target(False)
        self.frame.set_halign(Gtk.Align.FILL)
        self.frame.set_valign(Gtk.Align.FILL)
        self.frame.set_hexpand(True)
        self.frame.set_vexpand(True)
        self.frame.set_visible(False)
        self.add_overlay(self.frame)

        self.handle = Gtk.Box()
        self.handle.add_css_class("fw-image-handle")
        self.handle.set_halign(Gtk.Align.END)
        self.handle.set_valign(Gtk.Align.END)
        self.handle.set_tooltip_text("Drag to resize image")
        self.handle.set_size_request(16, 16)
        self.handle.set_visible(False)
        try:
            self.handle.set_cursor(Gdk.Cursor.new_from_name("nwse-resize", None))
        except Exception:
            pass
        self.add_overlay(self.handle)

        self._build_controllers()
        self._apply_size()

    # ------------------------------------------------------------- geometry
    @property
    def base_width(self) -> float:
        return self._base_width

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def max_base_width(self) -> float:
        return self._max_base_width

    @property
    def selected(self) -> bool:
        return self._selected

    def requested_size(self) -> tuple[float, float]:
        width = self._base_width
        height = width * self.natural_height / self.natural_width
        return width, height

    def effective_base_width(self) -> float:
        return max(MIN_IMAGE_WIDTH, min(self._base_width, self._max_base_width))

    def base_size(self) -> tuple[float, float]:
        width = self.effective_base_width()
        height = width * self.natural_height / self.natural_width
        return width, height

    def display_size(self) -> tuple[int, int]:
        width, height = self.base_size()
        return (
            max(1, int(round(width * self._zoom))),
            max(1, int(round(height * self._zoom))),
        )

    def _apply_size(self) -> None:
        width, height = self.display_size()
        self._display_width = width
        self._display_height = height
        self.picture.set_size_request(width, height)
        self.set_size_request(width, height)

    def set_base_width(self, width: float) -> float:
        """Set the width in 100%-zoom page pixels, clamped to valid limits."""
        try:
            value = float(width)
        except (TypeError, ValueError):
            value = self._base_width
        if value != value or value in (float("inf"), float("-inf")):
            value = self._base_width
        self._base_width = max(
            MIN_IMAGE_WIDTH, min(value, self._max_base_width)
        )
        self._apply_size()
        return self._base_width

    def set_layout(self, zoom: float, max_base_width: float) -> float:
        """Apply the editor zoom and the largest width that fits the page."""
        self._zoom = max(0.05, float(zoom))
        self._max_base_width = max(MIN_IMAGE_WIDTH, float(max_base_width))
        self._apply_size()
        return self.base_size()[0]

    # ------------------------------------------------------------ selection
    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        self.frame.set_visible(self._selected)
        self.handle.set_visible(self._selected)
        if self._selected:
            self.add_css_class("fw-image-selected")
        else:
            self.remove_css_class("fw-image-selected")

    # ---------------------------------------------------------- controllers
    def _build_controllers(self) -> None:
        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_click_pressed)
        self.add_controller(click)

        right = Gtk.GestureClick()
        right.set_button(3)
        right.connect("pressed", self._on_right_click)
        self.add_controller(right)

        handle_click = Gtk.GestureClick()
        handle_click.set_button(1)
        handle_click.connect("pressed", self._on_handle_pressed)
        self.handle.add_controller(handle_click)

        self._drag = Gtk.GestureDrag()
        self._drag.connect("drag-begin", self._on_drag_begin)
        self._drag.connect("drag-update", self._on_drag_update)
        self._drag.connect("drag-end", self._on_drag_end)
        self.handle.add_controller(self._drag)

    @staticmethod
    def _claim(gesture) -> None:
        try:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        except Exception:
            pass

    def _on_click_pressed(self, gesture, n_press, _x, _y) -> None:
        self._claim(gesture)
        self.editor._select_image(self.anchor)
        if n_press >= 2 and hasattr(self.editor, "_open_image_size_dialog"):
            self.editor._open_image_size_dialog(self.anchor)

    def _on_right_click(self, gesture, _n_press, x, y) -> None:
        self._claim(gesture)
        self.editor._select_image(self.anchor)
        self.editor._show_image_menu(self.anchor, self, x, y)

    def _on_handle_pressed(self, gesture, _n_press, _x, _y) -> None:
        self._claim(gesture)
        self.editor._select_image(self.anchor)

    # --------------------------------------------------------------- resize
    def _on_drag_begin(self, gesture, _start_x, _start_y) -> None:
        self._claim(gesture)
        self._dragging = True
        self._drag_start_width = self.effective_base_width()
        self.editor._select_image(self.anchor)
        self.add_css_class("fw-image-dragging")

    def _drag_target_width(self, offset_x: float, offset_y: float) -> float:
        start = self._drag_start_width
        width_px = start * self._zoom
        height_px = width_px * self.natural_height / self.natural_width
        denominator = width_px * width_px + height_px * height_px
        if denominator <= 0.0:
            return start
        # Project the pointer movement onto the image diagonal so dragging
        # the corner right/down grows it and left/up shrinks it naturally.
        factor = 1.0 + (offset_x * width_px + offset_y * height_px) / denominator
        return start * factor

    def _on_drag_update(self, _gesture, offset_x, offset_y) -> None:
        if not self._dragging:
            return
        target = self._drag_target_width(offset_x, offset_y)
        self.editor._on_image_resize(self.anchor, target, finished=False)

    def _on_drag_end(self, _gesture, offset_x, offset_y) -> None:
        if not self._dragging:
            return
        self._dragging = False
        target = self._drag_target_width(offset_x, offset_y)
        self.remove_css_class("fw-image-dragging")
        self.editor._on_image_resize(self.anchor, target, finished=True)
        try:
            self.editor.grab_focus()
        except Exception:
            pass
