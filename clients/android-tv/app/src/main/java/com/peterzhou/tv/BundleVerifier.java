package com.peterzhou.tv;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashMap;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

final class BundleVerifier {
    static final String SCHEMA = "tv_content_bundle.v1";
    static final String RENDERER = "peter-zhou-tv-webview-v1";

    static final class VerifiedBundle {
        final String bundleId;
        final File root;
        final String entrypoint;
        final Map<String, String> mimeTypes;

        VerifiedBundle(String bundleId, File root, String entrypoint, Map<String, String> mimeTypes) {
            this.bundleId = bundleId;
            this.root = root;
            this.entrypoint = entrypoint;
            this.mimeTypes = mimeTypes;
        }
    }

    private BundleVerifier() {}

    static VerifiedBundle verify(File bundlesRoot, String requestedBundleId)
            throws IOException, JSONException, NoSuchAlgorithmException {
        if (requestedBundleId == null || !requestedBundleId.matches("[A-Za-z0-9._-]{1,96}")) {
            throw new IOException("Invalid content bundle id");
        }
        File root = new File(bundlesRoot, requestedBundleId).getCanonicalFile();
        if (!isContained(bundlesRoot.getCanonicalFile(), root) || !root.isDirectory()) {
            throw new FileNotFoundException("Content bundle is unavailable");
        }
        JSONObject manifest = new JSONObject(
                new String(readAllBytes(new File(root, "manifest.json")), StandardCharsets.UTF_8)
        );
        if (!SCHEMA.equals(manifest.optString("schema_version"))
                || !requestedBundleId.equals(manifest.optString("bundle_id"))
                || !RENDERER.equals(manifest.optString("renderer_compatibility_version"))) {
            throw new IOException("Unsupported content bundle manifest");
        }
        String entrypoint = manifest.optString("entrypoint");
        JSONArray files = manifest.optJSONArray("files");
        if (!"index.html".equals(entrypoint) || files == null || files.length() == 0) {
            throw new IOException("Content bundle has no valid entrypoint");
        }
        Map<String, String> mimeTypes = new HashMap<>();
        boolean entrypointVerified = false;
        for (int index = 0; index < files.length(); index += 1) {
            JSONObject item = files.getJSONObject(index);
            String relative = item.optString("path");
            File file = new File(root, relative).getCanonicalFile();
            if (relative.isEmpty() || !isContained(root, file) || !file.isFile()) {
                throw new IOException("Content bundle contains an invalid path");
            }
            if (file.length() != item.optLong("size", -1L)
                    || !sha256(file).equals(item.optString("sha256"))) {
                throw new IOException("Content bundle file verification failed");
            }
            mimeTypes.put(relative, item.optString("mime_type", "application/octet-stream"));
            entrypointVerified |= entrypoint.equals(relative);
        }
        if (!entrypointVerified) {
            throw new IOException("Content bundle entrypoint is not verified");
        }
        return new VerifiedBundle(requestedBundleId, root, entrypoint, mimeTypes);
    }

    private static boolean isContained(File root, File candidate) {
        String rootPath = root.getPath() + File.separator;
        return candidate.getPath().equals(root.getPath()) || candidate.getPath().startsWith(rootPath);
    }

    private static String sha256(File file) throws IOException, NoSuchAlgorithmException {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] buffer = new byte[1024 * 1024];
        try (BufferedInputStream input = new BufferedInputStream(new FileInputStream(file))) {
            int count;
            while ((count = input.read(buffer)) != -1) {
                digest.update(buffer, 0, count);
            }
        }
        StringBuilder output = new StringBuilder();
        for (byte value : digest.digest()) {
            output.append(String.format("%02x", value & 0xff));
        }
        return output.toString();
    }

    private static byte[] readAllBytes(File file) throws IOException {
        byte[] buffer = new byte[64 * 1024];
        try (
                BufferedInputStream input = new BufferedInputStream(new FileInputStream(file));
                ByteArrayOutputStream output = new ByteArrayOutputStream()
        ) {
            int count;
            while ((count = input.read(buffer)) != -1) {
                output.write(buffer, 0, count);
            }
            return output.toByteArray();
        }
    }
}
