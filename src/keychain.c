/* Reads and writes one generic password in the person's login Keychain. Values never reach a
 * command line, where other processes could read them. */
#define _DARWIN_C_SOURCE
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#ifdef __APPLE__
#include <Security/Security.h>
#include <limits.h>
#include <stdlib.h>

static CFStringRef text(const uint8_t *p, size_t n) {
    return CFStringCreateWithBytes(NULL, p, (CFIndex)n, kCFStringEncodingUTF8, false);
}

/* The query for a folder's item. The account is the folder's real path, so that a relative path or
 * a symlink finds the same item, and two folders never share one. The caller releases it. */
static CFMutableDictionaryRef item(const uint8_t *service, size_t service_len, const uint8_t *folder, size_t folder_len) {
    char path[PATH_MAX], real[PATH_MAX];
    if (folder_len == 0 || folder_len >= sizeof path || memchr(folder, 0, folder_len)) return NULL;
    memcpy(path, folder, folder_len);
    path[folder_len] = 0;
    if (!realpath(path, real)) return NULL;
    CFStringRef s = text(service, service_len), a = text((const uint8_t *)real, strlen(real));
    CFMutableDictionaryRef q = NULL;
    if (s && a) q = CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (q) {
        CFDictionarySetValue(q, kSecClass, kSecClassGenericPassword);
        CFDictionarySetValue(q, kSecAttrService, s);
        CFDictionarySetValue(q, kSecAttrAccount, a);
    }
    if (s) CFRelease(s);
    if (a) CFRelease(a);
    return q;
}

/* Copies the value into `out` when it fits. `len` is its full size either way. */
int32_t infuse_keychain_read(const uint8_t *service, size_t service_len, const uint8_t *folder, size_t folder_len,
                             uint8_t *out, size_t cap, uint64_t *len) {
    *len = 0;
    CFMutableDictionaryRef q = item(service, service_len, folder, folder_len);
    if (!q) return errSecParam;
    CFDictionarySetValue(q, kSecReturnData, kCFBooleanTrue);
    CFDictionarySetValue(q, kSecMatchLimit, kSecMatchLimitOne);
    CFTypeRef found = NULL;
    OSStatus status = SecItemCopyMatching(q, &found);
    CFRelease(q);
    if (status == errSecSuccess && (!found || CFGetTypeID(found) != CFDataGetTypeID())) status = errSecDecode;
    if (status == errSecSuccess) {
        size_t n = (size_t)CFDataGetLength((CFDataRef)found);
        *len = n;
        if (n > 0 && n <= cap) memcpy(out, CFDataGetBytePtr((CFDataRef)found), n);
    }
    if (found) CFRelease(found);
    return status;
}

int32_t infuse_keychain_write(const uint8_t *service, size_t service_len, const uint8_t *folder, size_t folder_len,
                              const uint8_t *value, size_t value_len) {
    CFMutableDictionaryRef q = item(service, service_len, folder, folder_len);
    CFDataRef data = CFDataCreate(NULL, value, (CFIndex)value_len);
    CFMutableDictionaryRef change = CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    OSStatus status = q ? errSecAllocate : errSecParam;
    if (q && data && change) {
        CFDictionarySetValue(change, kSecValueData, data);
        status = SecItemUpdate(q, change);
        if (status == errSecItemNotFound) {
            CFDictionarySetValue(q, kSecValueData, data);
            status = SecItemAdd(q, NULL);
        }
    }
    if (change) CFRelease(change);
    if (data) CFRelease(data);
    if (q) CFRelease(q);
    return status;
}

/* Writes the system's words for `status` and returns their length. */
uint64_t infuse_keychain_explain(int32_t status, uint8_t *out, size_t cap) {
    CFStringRef s = SecCopyErrorMessageString(status, NULL);
    if (!s) return 0;
    CFIndex used = 0;
    CFStringGetBytes(s, CFRangeMake(0, CFStringGetLength(s)), kCFStringEncodingUTF8, '?', false, out, (CFIndex)cap, &used);
    CFRelease(s);
    return (uint64_t)used;
}

#else /* Only a Mac has a Keychain. `infuse.store` keeps a private file elsewhere. */

int32_t infuse_keychain_read(const uint8_t *service, size_t service_len, const uint8_t *folder, size_t folder_len,
                             uint8_t *out, size_t cap, uint64_t *len) {
    (void)service; (void)service_len; (void)folder; (void)folder_len; (void)out; (void)cap;
    *len = 0;
    return -4;
}

int32_t infuse_keychain_write(const uint8_t *service, size_t service_len, const uint8_t *folder, size_t folder_len,
                              const uint8_t *value, size_t value_len) {
    (void)service; (void)service_len; (void)folder; (void)folder_len; (void)value; (void)value_len;
    return -4;
}

uint64_t infuse_keychain_explain(int32_t status, uint8_t *out, size_t cap) {
    (void)status; (void)out; (void)cap;
    return 0;
}
#endif
