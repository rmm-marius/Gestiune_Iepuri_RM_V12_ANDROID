#include "document_gateway.h"

#include <QDateTime>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJniEnvironment>
#include <QJniObject>
#include <QMutex>
#include <QMutexLocker>
#include <QStandardPaths>
#include <QString>

#ifdef Q_OS_ANDROID
#include <QtCore/private/qandroidextras_p.h>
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

void docLog(const QString &message) {
    qInfo().noquote() << "[DOCIO-CPP]" << message;
}

void setResult(
    State state,
    const QString &error = QString(),
    qint64 bytes = 0,
    const QString &localPath = QString(),
    const QString &uri = QString(),
    const QString &displayName = QString()) {
    QMutexLocker locker(&g_mutex);
    g_result.state = state;
    g_result.bytes = bytes;
    g_result.localPath = localPath;
    g_result.uri = uri;
    g_result.displayName = displayName;
    g_result.error = error;

    docLog(QStringLiteral("RESULT state=%1 bytes=%2 path=%3 uri=%4 error=%5")
               .arg(static_cast<int>(state))
               .arg(bytes)
               .arg(localPath)
               .arg(uri)
               .arg(error));
}

QString cacheDirectory() {
    QString root = QStandardPaths::writableLocation(QStandardPaths::CacheLocation);
    if (root.isEmpty())
        root = QDir::tempPath();

    const QString directory =
        QDir(root).filePath(QStringLiteral("GestiuneIepuriRM"));

    if (!QDir().mkpath(directory))
        throw QStringLiteral("Cannot create private cache directory: ") + directory;

    docLog(QStringLiteral("CACHE_DIRECTORY path=%1").arg(directory));
    return directory;
}

#ifdef Q_OS_ANDROID

QJniObject contentResolver() {
    docLog(QStringLiteral("CONTENT_RESOLVER_REQUEST"));
    QJniObject context(QtAndroidPrivate::context());
    if (!context.isValid()) {
        docLog(QStringLiteral("CONTENT_RESOLVER_CONTEXT_INVALID"));
        return QJniObject();
    }

    QJniObject resolver = context.callObjectMethod(
        "getContentResolver",
        "()Landroid/content/ContentResolver;");

    docLog(QStringLiteral("CONTENT_RESOLVER_RESULT valid=%1")
               .arg(resolver.isValid()));
    return resolver;
}

QString queryDisplayName(
    const QJniObject &resolver,
    const QJniObject &uri) {
    docLog(QStringLiteral("DISPLAY_NAME_QUERY_START"));

    QJniObject cursor = resolver.callObjectMethod(
        "query",
        "(Landroid/net/Uri;[Ljava/lang/String;Ljava/lang/String;[Ljava/lang/String;Ljava/lang/String;)Landroid/database/Cursor;",
        uri.object(),
        nullptr,
        nullptr,
        nullptr,
        nullptr);

    if (!cursor.isValid()) {
        docLog(QStringLiteral("DISPLAY_NAME_CURSOR_INVALID"));
        return QString();
    }

    QString name;
    const bool moved = cursor.callMethod<jboolean>("moveToFirst", "()Z");

    if (moved) {
        QJniObject columnName =
            QJniObject::fromString(QStringLiteral("_display_name"));
        const int index = cursor.callMethod<jint>(
            "getColumnIndex",
            "(Ljava/lang/String;)I",
            columnName.object<jstring>());

        if (index >= 0) {
            QJniObject value = cursor.callObjectMethod(
                "getString",
                "(I)Ljava/lang/String;",
                index);
            if (value.isValid())
                name = value.toString();
        }
    }

    cursor.callMethod<void>("close", "()V");
    docLog(QStringLiteral("DISPLAY_NAME_QUERY_END name=%1").arg(name));
    return name;
}

qint64 copyInputStreamToFile(
    const QJniObject &resolver,
    const QJniObject &uri,
    const QString &targetPath) {
    docLog(QStringLiteral("INPUT_STREAM_OPEN target=%1").arg(targetPath));

    QJniObject input = resolver.callObjectMethod(
        "openInputStream",
        "(Landroid/net/Uri;)Ljava/io/InputStream;",
        uri.object());

    if (!input.isValid())
        throw QStringLiteral("ContentResolver returned a null InputStream.");

    docLog(QStringLiteral("INPUT_STREAM_OK"));

    QFile output(targetPath);
    if (!output.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        input.callMethod<void>("close", "()V");
        throw QStringLiteral("Cannot open local cache file: ") +
            output.errorString();
    }

    QJniEnvironment environment;
    jbyteArray buffer = environment->NewByteArray(256 * 1024);
    if (!buffer) {
        output.close();
        input.callMethod<void>("close", "()V");
        throw QStringLiteral("Cannot allocate Android read buffer.");
    }

    qint64 total = 0;

    while (true) {
        const jint count =
            input.callMethod<jint>("read", "([B)I", buffer);

        if (count < 0)
            break;
        if (count == 0)
            continue;

        QByteArray chunk(count, Qt::Uninitialized);
        environment->GetByteArrayRegion(
            buffer,
            0,
            count,
            reinterpret_cast<jbyte *>(chunk.data()));

        const qint64 written = output.write(chunk);
        if (written != count) {
            environment->DeleteLocalRef(buffer);
            output.close();
            input.callMethod<void>("close", "()V");
            throw QStringLiteral("Incomplete write to local cache file.");
        }

        total += count;
    }

    environment->DeleteLocalRef(buffer);

    if (!output.flush()) {
        output.close();
        input.callMethod<void>("close", "()V");
        throw QStringLiteral("Cannot flush local cache file.");
    }

    output.close();
    input.callMethod<void>("close", "()V");

    docLog(QStringLiteral("INPUT_COPY_FINISHED bytes=%1 target=%2")
               .arg(total)
               .arg(targetPath));
    return total;
}

qint64 copyFileToOutputStream(
    const QString &sourcePath,
    const QJniObject &resolver,
    const QJniObject &uri) {
    docLog(QStringLiteral("OUTPUT_STREAM_OPEN source=%1").arg(sourcePath));

    QFile input(sourcePath);
    if (!input.open(QIODevice::ReadOnly))
        throw QStringLiteral("Cannot open local export file: ") +
            input.errorString();

    QJniObject mode = QJniObject::fromString(QStringLiteral("wt"));
    QJniObject output = resolver.callObjectMethod(
        "openOutputStream",
        "(Landroid/net/Uri;Ljava/lang/String;)Ljava/io/OutputStream;",
        uri.object(),
        mode.object<jstring>());

    if (!output.isValid())
        throw QStringLiteral("ContentResolver returned a null OutputStream.");

    docLog(QStringLiteral("OUTPUT_STREAM_OK"));

    qint64 total = 0;

    while (!input.atEnd()) {
        const QByteArray chunk = input.read(256 * 1024);

        if (chunk.isEmpty() && input.error() != QFile::NoError)
            throw QStringLiteral("Error reading local export file: ") +
                input.errorString();

        if (chunk.isEmpty())
            continue;

        QJniEnvironment environment;
        jbyteArray array = environment->NewByteArray(chunk.size());
        if (!array)
            throw QStringLiteral("Cannot allocate Android write buffer.");

        environment->SetByteArrayRegion(
            array,
            0,
            chunk.size(),
            reinterpret_cast<const jbyte *>(chunk.constData()));

        output.callMethod<void>(
            "write",
            "([BII)V",
            array,
            0,
            chunk.size());

        environment->DeleteLocalRef(array);
        total += chunk.size();
    }

    output.callMethod<void>("flush", "()V");
    output.callMethod<void>("close", "()V");
    input.close();

    docLog(QStringLiteral("OUTPUT_COPY_FINISHED bytes=%1 source=%2")
               .arg(total)
               .arg(sourcePath));
    return total;
}

class ActivityResultReceiver final : public QAndroidActivityResultReceiver {
public:
    void handleActivityResult(
        int receiverRequestCode,
        int resultCode,
        const QJniObject &data) override {
        docLog(QStringLiteral("ACTIVITY_RESULT request=%1 result=%2 dataValid=%3")
                   .arg(receiverRequestCode)
                   .arg(resultCode)
                   .arg(data.isValid()));

        constexpr int ResultOk = -1;

        if (resultCode != ResultOk || !data.isValid()) {
            docLog(QStringLiteral("ACTIVITY_RESULT_CANCELLED"));
            setResult(State::Cancelled);
            return;
        }

        QJniObject uri =
            data.callObjectMethod("getData", "()Landroid/net/Uri;");

        if (!uri.isValid()) {
            setResult(
                State::Failed,
                QStringLiteral("Android picker returned no URI."));
            return;
        }

        const QString uriText = uri.toString();
        docLog(QStringLiteral("URI_RECEIVED value=%1").arg(uriText));

        try {
            QJniObject resolver = contentResolver();
            if (!resolver.isValid())
                throw QStringLiteral("Unable to obtain Android ContentResolver.");

            const QString name = queryDisplayName(resolver, uri);

            QString pendingLocal;
            QString suffix;
            {
                QMutexLocker locker(&g_mutex);
                pendingLocal = g_pending_local_path;
                suffix = g_pending_suffix;
            }

            if (pendingLocal.isEmpty()) {
                const QString target = QDir(cacheDirectory()).filePath(
                    QStringLiteral("saf_%1%2")
                        .arg(QDateTime::currentMSecsSinceEpoch())
                        .arg(suffix));

                docLog(QStringLiteral("OPEN_COPY_START target=%1 suffix=%2")
                           .arg(target)
                           .arg(suffix));

                const qint64 bytes =
                    copyInputStreamToFile(resolver, uri, target);
                const qint64 localSize = QFileInfo(target).size();

                docLog(QStringLiteral("OPEN_COPY_VERIFY bytes=%1 localSize=%2")
                           .arg(bytes)
                           .arg(localSize));

                if (bytes <= 0 || bytes != localSize)
                    throw QStringLiteral(
                        "Incomplete SAF read: bytes=%1 local=%2")
                        .arg(bytes)
                        .arg(localSize);

                setResult(
                    State::Success,
                    QString(),
                    bytes,
                    target,
                    uriText,
                    name);
            } else {
                const qint64 sourceSize = QFileInfo(pendingLocal).size();

                docLog(QStringLiteral("SAVE_COPY_START source=%1 size=%2")
                           .arg(pendingLocal)
                           .arg(sourceSize));

                const qint64 bytes =
                    copyFileToOutputStream(pendingLocal, resolver, uri);

                docLog(QStringLiteral("SAVE_COPY_VERIFY bytes=%1 sourceSize=%2")
                           .arg(bytes)
                           .arg(sourceSize));

                if (bytes <= 0 || bytes != sourceSize)
                    throw QStringLiteral(
                        "Incomplete SAF write: bytes=%1 source=%2")
                        .arg(bytes)
                        .arg(sourceSize);

                setResult(
                    State::Success,
                    QString(),
                    bytes,
                    pendingLocal,
                    uriText,
                    name);
            }
        } catch (const QString &error) {
            docLog(QStringLiteral("ACTIVITY_RESULT_ERROR message=%1").arg(error));
            setResult(State::Failed, error);
        }
    }
};

ActivityResultReceiver g_receiver;

bool startIntent(const QJniObject &intent, int requestCode) {
    if (!intent.isValid()) {
        docLog(QStringLiteral("START_ACTIVITY_INVALID_INTENT request=%1")
                   .arg(requestCode));
        return false;
    }

    docLog(QStringLiteral("START_ACTIVITY request=%1").arg(requestCode));
    QtAndroidPrivate::startActivity(intent, requestCode, &g_receiver);
    docLog(QStringLiteral("START_ACTIVITY_DISPATCHED request=%1")
               .arg(requestCode));
    return true;
}

#endif

const char *stableUtf8(const QString &value, QByteArray &storage) {
    storage = value.toUtf8();
    return storage.constData();
}

} // namespace

extern "C" {

int dg_open_document(const char *mimeType, const char *suffix) {
#ifdef Q_OS_ANDROID
    docLog(QStringLiteral("OPEN_REQUEST mime=%1 suffix=%2 currentState=%3")
               .arg(QString::fromUtf8(mimeType ? mimeType : "*/*"))
               .arg(QString::fromUtf8(suffix ? suffix : ""))
               .arg(dg_state()));

    if (dg_state() == static_cast<int>(State::Pending)) {
        docLog(QStringLiteral("OPEN_REJECTED_ALREADY_PENDING"));
        return 0;
    }

    {
        QMutexLocker locker(&g_mutex);
        g_result = ResultData{};
        g_result.state = State::Pending;
        g_pending_local_path.clear();
        g_pending_suffix = QString::fromUtf8(suffix ? suffix : "");
    }

    QJniObject action =
        QJniObject::fromString(QStringLiteral("android.intent.action.OPEN_DOCUMENT"));
    QJniObject intent(
        "android/content/Intent",
        "(Ljava/lang/String;)V",
        action.object<jstring>());

    QJniObject category =
        QJniObject::fromString(QStringLiteral("android.intent.category.OPENABLE"));
    intent.callObjectMethod(
        "addCategory",
        "(Ljava/lang/String;)Landroid/content/Intent;",
        category.object<jstring>());

    QJniObject mime = QJniObject::fromString(
        QString::fromUtf8(mimeType ? mimeType : "*/*"));
    intent.callObjectMethod(
        "setType",
        "(Ljava/lang/String;)Landroid/content/Intent;",
        mime.object<jstring>());

    if (!startIntent(intent, kOpenRequest)) {
        setResult(
            State::Failed,
            QStringLiteral("Unable to start ACTION_OPEN_DOCUMENT."));
        return 0;
    }

    return 1;
#else
    Q_UNUSED(mimeType)
    Q_UNUSED(suffix)
    setResult(
        State::Failed,
        QStringLiteral("Android document gateway called on non-Android platform."));
    return 0;
#endif
}

int dg_create_document(
    const char *localPath,
    const char *mimeType,
    const char *suggestedName) {
#ifdef Q_OS_ANDROID
    const QString source = QString::fromUtf8(localPath ? localPath : "");

    docLog(QStringLiteral("CREATE_REQUEST source=%1 mime=%2 name=%3 currentState=%4")
               .arg(source)
               .arg(QString::fromUtf8(
                   mimeType ? mimeType : "application/octet-stream"))
               .arg(QString::fromUtf8(
                   suggestedName ? suggestedName : "document.bin"))
               .arg(dg_state()));

    if (dg_state() == static_cast<int>(State::Pending)) {
        docLog(QStringLiteral("CREATE_REJECTED_ALREADY_PENDING"));
        return 0;
    }

    if (!QFileInfo::exists(source) || QFileInfo(source).size() <= 0) {
        setResult(
            State::Failed,
            QStringLiteral("Local export file is missing or empty."));
        return 0;
    }

    {
        QMutexLocker locker(&g_mutex);
        g_result = ResultData{};
        g_result.state = State::Pending;
        g_pending_local_path = source;
        g_pending_suffix.clear();
    }

    QJniObject action = QJniObject::fromString(
        QStringLiteral("android.intent.action.CREATE_DOCUMENT"));
    QJniObject intent(
        "android/content/Intent",
        "(Ljava/lang/String;)V",
        action.object<jstring>());

    QJniObject category =
        QJniObject::fromString(QStringLiteral("android.intent.category.OPENABLE"));
    intent.callObjectMethod(
        "addCategory",
        "(Ljava/lang/String;)Landroid/content/Intent;",
        category.object<jstring>());

    QJniObject mime = QJniObject::fromString(QString::fromUtf8(
        mimeType ? mimeType : "application/octet-stream"));
    intent.callObjectMethod(
        "setType",
        "(Ljava/lang/String;)Landroid/content/Intent;",
        mime.object<jstring>());

    QJniObject titleKey =
        QJniObject::fromString(QStringLiteral("android.intent.extra.TITLE"));
    QJniObject titleValue = QJniObject::fromString(QString::fromUtf8(
        suggestedName ? suggestedName : "document.bin"));
    intent.callObjectMethod(
        "putExtra",
        "(Ljava/lang/String;Ljava/lang/String;)Landroid/content/Intent;",
        titleKey.object<jstring>(),
        titleValue.object<jstring>());

    if (!startIntent(intent, kCreateRequest)) {
        setResult(
            State::Failed,
            QStringLiteral("Unable to start ACTION_CREATE_DOCUMENT."));
        return 0;
    }

    return 1;
#else
    Q_UNUSED(localPath)
    Q_UNUSED(mimeType)
    Q_UNUSED(suggestedName)
    setResult(
        State::Failed,
        QStringLiteral("Android document gateway called on non-Android platform."));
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
    docLog(QStringLiteral("CLEAR_REQUEST"));
    QMutexLocker locker(&g_mutex);
    g_result = ResultData{};
    g_pending_local_path.clear();
    g_pending_suffix.clear();
}

} // extern "C"
