int scale_read(void) { return 0; }
int scale_name(char *name, unsigned long size) { return size ? (*name = 0) : 0; }
