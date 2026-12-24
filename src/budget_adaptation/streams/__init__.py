"""Phase 3 data streams (M3): validation-stage inputs and the gate that is the only path to labels."""
from .data import LabelAccessError, StreamData, StreamError, load_real_streams, synthetic_stream
from .gate import MISSING_LABEL, WITHHELD_FINAL_TEST, LabelGate, LabelGateError, TrainingRows

__all__ = ["MISSING_LABEL", "WITHHELD_FINAL_TEST", "LabelAccessError", "LabelGate", "LabelGateError", "StreamData",
           "StreamError", "TrainingRows", "load_real_streams", "synthetic_stream"]
