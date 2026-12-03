#pragma once

#include <cstdint>

#if defined(_WIN32)
#define DOC_GATEWAY_EXPORT __declspec(dllexport)
#else
#define DOC_GATEWAY_EXPORT __attribute__((visibility("default")))
#endif

extern "C" {

// Starts Android ACTION_OPEN_DOCUMENT. Returns 1 when launched, 0 on error.
DOC_GATEWAY_EXPORT int dg_open_document(const char *mime_type, const char *suffix);

// Starts Android ACTION_CREATE_DOCUMENT and copies local_path into the selected URI.
// Returns 1 when launched, 0 on error.
DOC_GATEWAY_EXPORT int dg_create_document(
    const char *local_path,
    const char *mime_type,
    const char *suggested_name);

// Result state: 0 idle, 1 pending, 2 success, 3 cancelled, 4 failed.
DOC_GATEWAY_EXPORT int dg_state();
DOC_GATEWAY_EXPORT std::int64_t dg_bytes_copied();
DOC_GATEWAY_EXPORT const char *dg_local_path();
DOC_GATEWAY_EXPORT const char *dg_uri();
DOC_GATEWAY_EXPORT const char *dg_display_name();
DOC_GATEWAY_EXPORT const char *dg_error();
DOC_GATEWAY_EXPORT void dg_clear();

}
