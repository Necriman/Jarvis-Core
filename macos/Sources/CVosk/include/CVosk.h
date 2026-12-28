// Minimal C declarations for the Apache-2.0 Vosk runtime.
#pragma once
typedef struct VoskModel VoskModel;
typedef struct VoskRecognizer VoskRecognizer;
void vosk_set_log_level(int level);
VoskModel *vosk_model_new(const char *path);
void vosk_model_free(VoskModel *model);
VoskRecognizer *vosk_recognizer_new(VoskModel *model, float sample_rate);
void vosk_recognizer_free(VoskRecognizer *recognizer);
int vosk_recognizer_accept_waveform_s(VoskRecognizer *recognizer, const short *data, int length);
const char *vosk_recognizer_partial_result(VoskRecognizer *recognizer);
const char *vosk_recognizer_result(VoskRecognizer *recognizer);
const char *vosk_recognizer_final_result(VoskRecognizer *recognizer);
