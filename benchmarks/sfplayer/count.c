// Optional CPython probe for single-thread manual runs only.
// Compile as a shared library and call through ctypes.PyDLL with the GIL held.
#include <Python.h>

static PyMemAllocatorEx original;
static _Atomic size_t calls, bytes;

static void *count_calloc(void *ctx, size_t n, size_t size)
{
    ++calls;
    bytes += n * size;
    return original.calloc(ctx, n, size);
}

int count_blocks(PyObject *process, int blocks, size_t *stats)
{
    PyMem_GetAllocator(PYMEM_DOMAIN_RAW, &original);
    PyMemAllocatorEx probe = original;
    probe.calloc = count_calloc;
    calls = bytes = 0;
    PyMem_SetAllocator(PYMEM_DOMAIN_RAW, &probe);
    for (int i = 0; i < blocks; i++) {
        PyObject *result = PyObject_CallNoArgs(process);
        if (!result) {
            PyMem_SetAllocator(PYMEM_DOMAIN_RAW, &original);
            return -1;
        }
        Py_DECREF(result);
    }
    PyMem_SetAllocator(PYMEM_DOMAIN_RAW, &original);
    stats[0] = calls;
    stats[1] = bytes;
    return 0;
}

// Isolate the request pattern without DSP, decoding, or file access.
// No intervening sample traffic, so page faults on first use are excluded.
void requests(int blocks, int players, size_t items)
{
    for (int i = 0; i < blocks; i++) {
        for (int j = 0; j < players; j++) {
            void *a = PyMem_RawCalloc(items, sizeof(float));
            void *b = PyMem_RawCalloc(items, sizeof(float));
            PyMem_RawFree(a);
            PyMem_RawFree(b);
        }
    }
}
