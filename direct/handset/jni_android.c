#include <jni.h>
#include <stdlib.h>
#include <string.h>
#include "_cgo_export.h"

// The only native entry point accepts bounded UTF-8 JSON from app assets.
JNIEXPORT jbyteArray JNICALL
Java_dev_loomfleet_phone_NativePhone_dispatch(JNIEnv *env, jclass klass, jbyteArray input) {
    if (!input) return NULL;
    jsize n = (*env)->GetArrayLength(env, input);
    if (n < 1 || n > 110592) return NULL;
    jbyte *buf = (*env)->GetByteArrayElements(env, input, NULL);
    if (!buf) return NULL;
    char *output = loomphoneDispatch((char *)buf, n);
    (*env)->ReleaseByteArrayElements(env, input, buf, JNI_ABORT);
    if (!output) return NULL;
    jsize len = (jsize)strlen(output);
    jbyteArray result = (*env)->NewByteArray(env, len);
    if (result) (*env)->SetByteArrayRegion(env, result, 0, len, (const jbyte *)output);
    free(output);
    return result;
}
