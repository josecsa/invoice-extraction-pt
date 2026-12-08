"""Extractors turn a page into an :class:`~invoicept.schema.Invoice`.

``rules`` works on OCR output with layout-agnostic anchors and needs no model.
``vlm`` sends the page image to any OpenAI-compatible vision model endpoint.
Both feed the same repair and validation steps.
"""
