#include "document_gateway.h"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QDateTime>
#include <QFile>
#include <QFileInfo>
#include <QJniObject>
#include <QJniEnvironment>
#include <QMutex>
#include <QMutexLocker>
#include <QStandardPaths>
#include <QString>
#include <QThread>

#ifdef Q_OS_ANDROID
#include <QtCore/private/qandroidextras_p.h>
#include <QtCore/private/qandroidactivityresultreceiver_p.h>
#endif

namespace {

enum class State : int {
    Idle = 0,
    Pending = 1,
    Success = 2,
    Cancelled = 3,
    Failed = 4,
};

struct ResultData {
    State state = State::Idle;
    qint64 bytes = 0;
    QString localPath;
    QString uri;
    QString displayName;
    QString error;
};

QMutex g_mutex;
ResultData g_result;
QByteArray g_local_utf8;
QByteArray g_uri_utf8;
QByteArray g_name_utf8;
QByteArray g_error_utf8;

QString g_pending_local_path;
QString g_pending_suffix;
constexpr int kOpenRequest = 6401;
constexpr int kCreateRequest = 6402;

void setResult(State state, const QString &error = QString(), qint64 bytes = 0,
               const QString &localPath = QString(), const QString &uri = QString(),
               const QString &displayName = QString()) {
    QMutexLocker locker(&g_mutex);
    g_result.state = state;
    g_result.bytes = bytes;
    g_result.localPath = localPath;
    g_result.uri = uri;
    g_result.displayName = displayName;
    g_result.error = error;
}

QString cacheDirectory() {
    QString root = QStandardPaths::writableLocation(QStandardPaths::CacheLocation);
    if (root.isEmpty())
        root = QDir::tempPath();
    const QString dir = QDir(root).filePath(QStringLiteral("GestiuneIepuriRM"));
    QDir().mkpath(dir);
    return dir;
}

#ifdef Q_OS_ANDROID

QString jstringToQString(const QJniObject &value) {
    return value.isValid() ? value.toString() : QString();
}

QJniObject parseUri(const QString &uri) {
    return QJniObject::callStaticObjectMethod(
        "android/net/Uri", "parse", "(Ljava/lang/String;)Landroid/net/Uri;",
        QJniObject::fromString(uri).object<jstring>());
}

QString uriToString(jobject uriObject) {
    if (!uriObject)
        return QString();
    QJniObject uri(uriObject);
    return uri.callObjectMethod("toString", "()Ljava/lang/String;").toString();
}

QJniObject contentResolver() {
    QJniObject context(QtAndroidPrivate::context());
    return context.callObjectMethod(
        "getContentResolver", "()Landroid/content/ContentResolver;");
}

QString queryDisplayName(const QJniObject &resolver, const QJniObject &uri) {
    QJniObject cursor = resolver.callObjectMethod(
        "query",
        "(Landroid/net/Uri;[Ljava/lang/String;Ljava/lang/String;[Ljava/lang/String;Ljava/lang/String;)Landroid/database/Cursor;",
        uri.object(), nullptr, nullptr, nullptr, nullptr);
    if (!cursor.isValid())
        return QString();

    QString name;
    const bool moved = cursor.callMethod<jboolean>("moveToFirst", "()Z");
    if (moved) {
        QJniObject columnName = QJniObject::fromString(QStringLiteral("_display_name"));
        const int index = cursor.callMethod<jint>(
            "getColumnIndex", "(Ljava/lang/String;)I", columnName.object<jstring>());
        if (index >= 0) {
            QJniObject value = cursor.callObjectMethod(
                "getString", "(I)Ljava/lang/String;", index);
            name = jstringToQString(value);
        }
    }
    cursor.callMethod<void>("close", "()V");
    return name;
}

qint64 copyInputStreamToFile(const QJniObject &resolver, const QJniObject &uri,
                             const QString &targetPath) {
    QJniObject input = resolver.callObjectMethod(
        "openInputStream", "(Landroid/net/Uri;)Ljava/io/InputStream;", uri.object());
    if (!input.isValid())
        throw QStringLiteral("ContentResolver returned a null InputStream.");

    QFile output(targetPath);
    if (!output.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        input.callMethod<void>("close", "()V");
        throw QStringLiteral("Cannot open local cache file: ") + output.errorString();
    }

    QJniEnvironment env;
    jbyteArray buffer = env->NewByteArray(256 * 1024);
    qint64 total = 0;

    while (true) {
        const jint count = input.callMethod<jint>("read", "([B)I", buffer);
        if (count < 0)
            break;
        if (count == 0)
            continue;
        QByteArray chunk(count, Qt::Uninitialized);
        env->GetByteArrayRegion(buffer, 0, count, reinterpret_cast<jbyte *>(chunk.data()));
        if (output.write(chunk) != count) {
            env->DeleteLocalRef(buffer);
            input.callMethod<void>("close", "()V");
            throw QStringLiteral("Incomplete write to local cache file.");
        }
        total += count;
    }

    env->DeleteLocalRef(buffer);
    output.flush();
    output.close();
    input.callMethod<void>("close", "()V");
    return total;
}

qint64 copyFileToOutputStream(const QString &sourcePath, const QJniObject &resolver,
                              const QJniObject &uri) {
    QFile input(sourcePath);
    if (!input.open(QIODevice::ReadOnly))
        throw QStringLiteral("Cannot open local export file: ") + input.errorString();

    QJniObject output = resolver.callObjectMethod(
        "openOutputStream", "(Landroid/net/Uri;Ljava/lang/String;)Ljava/io/OutputStream;",
        uri.object(), QJniObject::fromString(QStringLiteral("wt")).object<jstring>());
    if (!output.isValid())
        throw QStringLiteral("ContentResolver returned a null OutputStream.");

    qint64 total = 0;
    while (!input.atEnd()) {
        const QByteArray chunk = input.read(256 * 1024);
        if (chunk.isEmpty() && input.error() != QFile::NoError)
            throw QStringLiteral("Error reading local export file: ") + input.errorString();

        QJniEnvironment env;
        jbyteArray array = env->NewByteArray(chunk.size());
        env->SetByteArrayRegion(array, 0, chunk.size(),
                                reinterpret_cast<const jbyte *>(chunk.constData()));
        output.callMethod<void>("write", "([BII)V", array, 0, chunk.size());
        env->DeleteLocalRef(array);
        total += chunk.size();
    }

    output.callMethod<void>("flush", "()V");
    output.callMethod<void>("close", "()V");
    input.close();
    return total;
}

class ActivityResultReceiver final : public QAndroidActivityResultReceiver {
public:
    void handleActivityResult(int receiverRequestCode, int resultCode,
                              const QJniObject &data) override {
        Q_UNUSED(receiverRequestCode)
        constexpr int ResultOk = -1;
        if (resultCode != ResultOk || !data.isValid()) {
            setResult(State::Cancelled);
            return;
        }

        QJniObject uri = data.callObjectMethod("getData", "()Landroid/net/Uri;");
        if (!uri.isValid()) {
            setResult(State::Failed, QStringLiteral("Android picker returned no URI."));
            return;
        }

        const QString uriText = uri.toString();

        try {
            QJniObject resolver = contentResolver();
            if (!resolver.isValid())
                throw QStringLiteral("Unable to obtain Android ContentResolver.");

            const QString name = queryDisplayName(resolver, uri);

            QMutexLocker locker(&g_mutex);
            const QString pendingLocal = g_pending_local_path;
            const QString suffix = g_pending_suffix;
            locker.unlock();

            if (pendingLocal.isEmpty()) {
                const QString target = QDir(cacheDirectory()).filePath(
                    QStringLiteral("saf_%1%2")
                        .arg(QDateTime::currentMSecsSinceEpoch())
                        .arg(suffix));
                const qint64 bytes = copyInputStreamToFile(resolver, uri, target);
                const qint64 localSize = QFileInfo(target).size();
                if (bytes <= 0 || bytes != localSize)
                    throw QStringLiteral("Incomplete SAF read: bytes=%1 local=%2")
                        .arg(bytes).arg(localSize);
                setResult(State::Success, QString(), bytes, target, uriText, name);
            } else {
                const qint64 sourceSize = QFileInfo(pendingLocal).size();
                const qint64 bytes = copyFileToOutputStream(pendingLocal, resolver, uri);
                if (bytes <= 0 || bytes != sourceSize)
                    throw QStringLiteral("Incomplete SAF write: bytes=%1 source=%2")
                        .arg(bytes).arg(sourceSize);
                setResult(State::Success, QString(), bytes, pendingLocal, uriText, name);
            }
        } catch (const QString &error) {
            setResult(State::Failed, error);
        }
    }
};

ActivityResultReceiver g_receiver;

bool startIntent(const QJniObject &intent, int requestCode) {
    if (!intent.isValid())
        return false;
    QtAndroidPrivate::startActivity(intent, requestCode, &g_receiver);
    return true;
}

#endif

const char *stableUtf8(const QString &value, QByteArray &storage) {
    storage = value.toUtf8();
    return storage.constData();
}

} // namespace

extern "C" {

int dg_open_document(const char *mime_type, const char *suffix) {
#ifdef Q_OS_ANDROID
    if (dg_state() == static_cast<int>(State::Pending))
        return 0;

    {
        QMutexLocker locker(&g_mutex);
        g_result = ResultData{};
        g_result.state = State::Pending;
        g_pending_local_path.clear();
        g_pending_suffix = QString::fromUtf8(suffix ? suffix : "");
    }

    QJniObject intent("android/content/Intent", "(Ljava/lang/String;)V",
                      QJniObject::fromString(QStringLiteral("android.intent.action.OPEN_DOCUMENT"))
                          .object<jstring>());
    intent.callObjectMethod("addCategory", "(Ljava/lang/String;)Landroid/content/Intent;",
                            QJniObject::fromString(QStringLiteral("android.intent.category.OPENABLE"))
                                .object<jstring>());
    intent.callObjectMethod("setType", "(Ljava/lang/String;)Landroid/content/Intent;",
                            QJniObject::fromString(QString::fromUtf8(
                                mime_type ? mime_type : "*/*"))
                                .object<jstring>());

    if (!startIntent(intent, kOpenRequest)) {
        setResult(State::Failed, QStringLiteral("Unable to start ACTION_OPEN_DOCUMENT."));
        return 0;
    }
    return 1;
#else
    Q_UNUSED(mime_type)
    Q_UNUSED(suffix)
    setResult(State::Failed, QStringLiteral("Android document gateway called on non-Android platform."));
    return 0;
#endif
}

int dg_create_document(const char *local_path, const char *mime_type,
                       const char *suggested_name) {
#ifdef Q_OS_ANDROID
    if (dg_state() == static_cast<int>(State::Pending))
        return 0;

    const QString source = QString::fromUtf8(local_path ? local_path : "");
    if (!QFileInfo::exists(source) || QFileInfo(source).size() <= 0) {
        setResult(State::Failed, QStringLiteral("Local export file is missing or empty."));
        return 0;
    }

    {
        QMutexLocker locker(&g_mutex);
        g_result = ResultData{};
        g_result.state = State::Pending;
        g_pending_local_path = source;
        g_pending_suffix.clear();
    }

    QJniObject intent("android/content/Intent", "(Ljava/lang/String;)V",
                      QJniObject::fromString(QStringLiteral("android.intent.action.CREATE_DOCUMENT"))
                          .object<jstring>());
    intent.callObjectMethod("addCategory", "(Ljava/lang/String;)Landroid/content/Intent;",
                            QJniObject::fromString(QStringLiteral("android.intent.category.OPENABLE"))
                                .object<jstring>());
    intent.callObjectMethod("setType", "(Ljava/lang/String;)Landroid/content/Intent;",
                            QJniObject::fromString(QString::fromUtf8(
                                mime_type ? mime_type : "application/octet-stream"))
                                .object<jstring>());
    intent.callObjectMethod("putExtra",
                            "(Ljava/lang/String;Ljava/lang/String;)Landroid/content/Intent;",
                            QJniObject::fromString(QStringLiteral("android.intent.extra.TITLE"))
                                .object<jstring>(),
                            QJniObject::fromString(QString::fromUtf8(
                                suggested_name ? suggested_name : "document.bin"))
                                .object<jstring>());

    if (!startIntent(intent, kCreateRequest)) {
        setResult(State::Failed, QStringLiteral("Unable to start ACTION_CREATE_DOCUMENT."));
        return 0;
    }
    return 1;
#else
    Q_UNUSED(local_path)
    Q_UNUSED(mime_type)
    Q_UNUSED(suggested_name)
    setResult(State::Failed, QStringLiteral("Android document gateway called on non-Android platform."));
    return 0;
#endif
}

int dg_state() {
    QMutexLocker locker(&g_mutex);
    return static_cast<int>(g_result.state);
}

std::int64_t dg_bytes_copied() {
    QMutexLocker locker(&g_mutex);
    return g_result.bytes;
}

const char *dg_local_path() {
    QMutexLocker locker(&g_mutex);
    return stableUtf8(g_result.localPath, g_local_utf8);
}

const char *dg_uri() {
    QMutexLocker locker(&g_mutex);
    return stableUtf8(g_result.uri, g_uri_utf8);
}

const char *dg_display_name() {
    QMutexLocker locker(&g_mutex);
    return stableUtf8(g_result.displayName, g_name_utf8);
}

const char *dg_error() {
    QMutexLocker locker(&g_mutex);
    return stableUtf8(g_result.error, g_error_utf8);
}

void dg_clear() {
    QMutexLocker locker(&g_mutex);
    g_result = ResultData{};
    g_pending_local_path.clear();
    g_pending_suffix.clear();
}

} // extern "C"
