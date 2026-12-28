int check_import(const char *file, const char *documents);
typedef char * (*choose_path)(void *, const char *);
int check_export(const char *documents, void *context, choose_path choose);
