extern int puts(const char *);
int main(void) {
    return puts("compiled=42") < 0;
}
