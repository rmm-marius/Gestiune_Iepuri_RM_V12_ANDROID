package org.qtproject.example.gestiuneiepuri;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.database.Cursor;

import org.qtproject.qt.android.bindings.QtActivity;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Native Android Storage Access Framework bridge for Gestiune Iepuri RM.
 *
 * The class is intentionally limited to document I/O. It does not change any
 * application, database, pedigree, reproduction, Excel, PDF, or UI logic.
 *
 * AndroidManifest.xml must use this class as the activity instead of QtActivity:
 * org.qtproject.example.gestiuneiepuri.AndroidDocumentBridge
 */
public class AndroidDocumentBridge extends QtActivity {
    private static final int REQUEST_OPEN_DOCUMENT = 6401;
    private static final int REQUEST_CREATE_DOCUMENT = 6402;
    private static final int BUFFER_SIZE = 256 * 1024;

    private static final Object RESULT_LOCK = new Object();

    private static AndroidDocumentBridge instance;
    private static volatile boolean pending = false;
    private static volatile boolean completed = false;
    private static volatile boolean cancelled = false;
    private static volatile String operation = "";
    private static volatile String resultPath = "";
    private static volatile String resultUri = "";
    private static volatile String resultName = "";
    private static volatile String errorMessage = "";
    private static volatile long bytesCopied = 0L;

    private static volatile String pendingLocalPath = "";
    private static volatile String pendingSuffix = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        instance = this;
        super.onCreate(savedInstanceState);
    }

    @Override
    protected void onDestroy() {
        if (instance == this) {
            instance = null;
        }
        super.onDestroy();
    }

    private static void resetState(String newOperation) {
        synchronized (RESULT_LOCK) {
            pending = true;
            completed = false;
            cancelled = false;
            operation = newOperation == null ? "" : newOperation;
            resultPath = "";
            resultUri = "";
            resultName = "";
            errorMessage = "";
            bytesCopied = 0L;
            pendingLocalPath = "";
            pendingSuffix = "";
        }
    }

    private static void finishSuccess(
            String path,
            String uri,
            String name,
            long copiedBytes) {
        synchronized (RESULT_LOCK) {
            resultPath = path == null ? "" : path;
            resultUri = uri == null ? "" : uri;
            resultName = name == null ? "" : name;
            bytesCopied = copiedBytes;
            errorMessage = "";
            cancelled = false;
            pending = false;
            completed = true;
            RESULT_LOCK.notifyAll();
        }
    }

    private static void finishCancelled() {
        synchronized (RESULT_LOCK) {
            pending = false;
            completed = true;
            cancelled = true;
            errorMessage = "";
            resultPath = "";
            resultUri = "";
            resultName = "";
            bytesCopied = 0L;
            RESULT_LOCK.notifyAll();
        }
    }

    private static void finishError(Throwable error) {
        synchronized (RESULT_LOCK) {
            pending = false;
            completed = true;
            cancelled = false;
            errorMessage = error == null
                    ? "Unknown Android document error."
                    : error.getClass().getSimpleName() + ": " + error.getMessage();
            resultPath = "";
            resultUri = "";
            resultName = "";
            bytesCopied = 0L;
            RESULT_LOCK.notifyAll();
        }
    }

    public static boolean isBridgeAvailable() {
        return instance != null;
    }

    public static boolean isPending() {
        return pending;
    }

    public static boolean isCompleted() {
        return completed;
    }

    public static boolean wasCancelled() {
        return cancelled;
    }

    public static String getOperation() {
        return operation;
    }

    public static String getResultPath() {
        return resultPath;
    }

    public static String getResultUri() {
        return resultUri;
    }

    public static String getResultName() {
        return resultName;
    }

    public static String getErrorMessage() {
        return errorMessage;
    }

    public static long getBytesCopied() {
        return bytesCopied;
    }

    public static void clearResult() {
        synchronized (RESULT_LOCK) {
            pending = false;
            completed = false;
            cancelled = false;
            operation = "";
            resultPath = "";
            resultUri = "";
            resultName = "";
            errorMessage = "";
            bytesCopied = 0L;
            pendingLocalPath = "";
            pendingSuffix = "";
        }
    }

    public static boolean requestOpenDocument(
            final String mimeType,
            final String suffix) {
        final AndroidDocumentBridge activity = instance;

        if (activity == null || pending) {
            return false;
        }

        resetState("OPEN");
        pendingSuffix = suffix == null ? "" : suffix;

        activity.runOnUiThread(() -> {
            try {
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType(
                        mimeType == null || mimeType.isEmpty()
                                ? "*/*"
                                : mimeType);
                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
                activity.startActivityForResult(intent, REQUEST_OPEN_DOCUMENT);
            } catch (Throwable error) {
                finishError(error);
            }
        });

        return true;
    }

    public static boolean requestCreateDocument(
            final String localPath,
            final String mimeType,
            final String suggestedName) {
        final AndroidDocumentBridge activity = instance;

        if (activity == null || pending) {
            return false;
        }

        File source = new File(localPath == null ? "" : localPath);

        if (!source.isFile() || source.length() <= 0L) {
            return false;
        }

        resetState("CREATE");
        pendingLocalPath = source.getAbsolutePath();

        activity.runOnUiThread(() -> {
            try {
                Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType(
                        mimeType == null || mimeType.isEmpty()
                                ? "application/octet-stream"
                                : mimeType);
                intent.putExtra(
                        Intent.EXTRA_TITLE,
                        suggestedName == null || suggestedName.isEmpty()
                                ? source.getName()
                                : suggestedName);
                intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
                activity.startActivityForResult(intent, REQUEST_CREATE_DOCUMENT);
            } catch (Throwable error) {
                finishError(error);
            }
        });

        return true;
    }

    @Override
    protected void onActivityResult(
            int requestCode,
            int resultCode,
            Intent data) {
        super.onActivityResult(requestCode, resultCode, data);

        if (requestCode != REQUEST_OPEN_DOCUMENT
                && requestCode != REQUEST_CREATE_DOCUMENT) {
            return;
        }

        if (resultCode != Activity.RESULT_OK
                || data == null
                || data.getData() == null) {
            finishCancelled();
            return;
        }

        final Uri uri = data.getData();

        try {
            int takeFlags = data.getFlags()
                    & (Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);

            try {
                getContentResolver().takePersistableUriPermission(
                        uri,
                        takeFlags);
            } catch (SecurityException ignored) {
                // Some document providers grant only temporary access.
            }

            if (requestCode == REQUEST_OPEN_DOCUMENT) {
                handleOpenDocument(uri);
            } else {
                handleCreateDocument(uri);
            }
        } catch (Throwable error) {
            finishError(error);
        }
    }

    private void handleOpenDocument(Uri uri) throws Exception {
        String displayName = queryDisplayName(uri);
        String suffix = pendingSuffix;

        if ((suffix == null || suffix.isEmpty())
                && displayName != null
                && displayName.contains(".")) {
            suffix = displayName.substring(displayName.lastIndexOf('.'));
        }

        if (suffix == null) {
            suffix = "";
        }

        File target = new File(
                getCacheDir(),
                "saf_open_" + System.currentTimeMillis() + suffix);

        long copied;

        try (InputStream input = getContentResolver().openInputStream(uri);
             OutputStream output = new FileOutputStream(target, false)) {
            if (input == null) {
                throw new IllegalStateException("ContentResolver returned a null InputStream.");
            }
            copied = copyStream(input, output);
        }

        if (copied <= 0L || !target.isFile() || target.length() != copied) {
            throw new IllegalStateException(
                    "Document copy failed: copied=" + copied
                            + ", localSize=" + target.length());
        }

        finishSuccess(
                target.getAbsolutePath(),
                uri.toString(),
                displayName,
                copied);
    }

    private void handleCreateDocument(Uri uri) throws Exception {
        File source = new File(pendingLocalPath);

        if (!source.isFile() || source.length() <= 0L) {
            throw new IllegalStateException("The local export file is missing or empty.");
        }

        long copied;

        try (InputStream input = new FileInputStream(source);
             OutputStream output = getContentResolver().openOutputStream(uri, "wt")) {
            if (output == null) {
                throw new IllegalStateException("ContentResolver returned a null OutputStream.");
            }
            copied = copyStream(input, output);
        }

        if (copied != source.length()) {
            throw new IllegalStateException(
                    "Incomplete document write: source=" + source.length()
                            + ", written=" + copied);
        }

        finishSuccess(
                source.getAbsolutePath(),
                uri.toString(),
                queryDisplayName(uri),
                copied);
    }

    private String queryDisplayName(Uri uri) {
        Cursor cursor = null;

        try {
            cursor = getContentResolver().query(
                    uri,
                    new String[]{OpenableColumns.DISPLAY_NAME},
                    null,
                    null,
                    null);

            if (cursor != null && cursor.moveToFirst()) {
                int index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (index >= 0) {
                    return cursor.getString(index);
                }
            }
        } catch (Throwable ignored) {
        } finally {
            if (cursor != null) {
                cursor.close();
            }
        }

        return "";
    }

    private static long copyStream(
            InputStream input,
            OutputStream output) throws Exception {
        byte[] buffer = new byte[BUFFER_SIZE];
        long total = 0L;

        while (true) {
            int count = input.read(buffer);

            if (count < 0) {
                break;
            }

            if (count == 0) {
                continue;
            }

            output.write(buffer, 0, count);
            total += count;
        }

        output.flush();
        return total;
    }
}
