# PS Link Samsung Tizen HDMI overlay receiver

This package is derived from the released GameTranslator v1.8.50 TV application source and the corresponding released TV package. Its original platform HDMI-source / overlay adapter is retained. PS-Link changes the companion discovery, pairing and caption transport to the authenticated PS-Link SSE bridge on port 8765.

The console must be connected to the television through its physical HDMI input. PS-Link on the phone runs the Chiaki Remote Play session, performs OCR and sends Arabic captions to this TV overlay. This television app does not display PS-Link's HLS video stream.

Source and licensing notices are in `docs/GAMETRANSLATOR_*`. A modified WGT/IPK must be packaged and signed as the PS-Link fork; original vendor signatures are not reused. Physical installation and HDMI validation on target hardware remain required.
