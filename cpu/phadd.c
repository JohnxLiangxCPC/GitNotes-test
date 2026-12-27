#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

typedef int32_t lanes __attribute__((vector_size(16)));

static void show(const char *name, lanes values) {
    printf("%s %d %d %d %d\n", name, values[0], values[1], values[2], values[3]);
}

int main(void) {
    lanes original = {1, 2, 4, 8};
    lanes same = original;
    lanes other = original;

    /* Use identical input values. Only operand aliasing should change. */
    __asm__ volatile ("phaddd %0, %0" : "+x" (same));
    __asm__ volatile ("phaddd %1, %0" : "+&x" (other) : "x" (original));

    show("input", original);
    show("same", same);
    show("distinct", other);
    lanes expected = {3, 12, 3, 12};
    int error = 0;
    for (int i = 0; i < 4; ++i)
        error |= same[i] != expected[i] || other[i] != expected[i];
    printf("PHADDD %s\n", error ? "FAIL" : "PASS");
    fflush(stdout);
    if (getpid() == 1)
        for (;;) pause();
    return error;
}
