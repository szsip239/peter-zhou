package com.peterzhou.tv;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.FileFilter;
import java.io.IOException;
import java.util.Comparator;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

final class BundleCache {
    private BundleCache() {}

    static BundleVerifier.VerifiedBundle prepare(File filesRoot, String bundleId) throws Exception {
        File bundlesRoot = new File(filesRoot, "bundles");
        if (!bundlesRoot.isDirectory() && !bundlesRoot.mkdirs()) {
            throw new IOException("Unable to create content cache");
        }
        try {
            return BundleVerifier.verify(bundlesRoot, bundleId);
        } catch (Exception staleOrMissing) {
            File destination = new File(bundlesRoot, bundleId);
            deleteRecursively(destination);
            File incoming = new File(new File(filesRoot, "incoming"), bundleId + ".zip");
            if (!incoming.isFile()) {
                throw staleOrMissing;
            }
            extract(incoming, destination);
            try {
                BundleVerifier.VerifiedBundle verified = BundleVerifier.verify(
                        bundlesRoot,
                        bundleId
                );
                if (!incoming.delete()) {
                    incoming.deleteOnExit();
                }
                prune(bundlesRoot, bundleId, 8);
                return verified;
            } catch (Exception invalid) {
                deleteRecursively(destination);
                throw invalid;
            }
        }
    }

    private static void extract(File archive, File destination) throws IOException {
        if (!destination.mkdirs()) {
            throw new IOException("Unable to create content bundle directory");
        }
        String root = destination.getCanonicalPath() + File.separator;
        byte[] buffer = new byte[64 * 1024];
        try (ZipInputStream input = new ZipInputStream(
                new BufferedInputStream(new FileInputStream(archive))
        )) {
            ZipEntry entry;
            while ((entry = input.getNextEntry()) != null) {
                if (entry.isDirectory()) {
                    continue;
                }
                File output = new File(destination, entry.getName()).getCanonicalFile();
                if (!output.getCanonicalPath().startsWith(root)) {
                    throw new IOException("Content bundle archive escaped its cache directory");
                }
                File parent = output.getParentFile();
                if (!parent.isDirectory() && !parent.mkdirs()) {
                    throw new IOException("Unable to create content bundle path");
                }
                try (FileOutputStream target = new FileOutputStream(output)) {
                    int count;
                    while ((count = input.read(buffer)) != -1) {
                        target.write(buffer, 0, count);
                    }
                    target.getFD().sync();
                }
            }
        }
    }

    private static void prune(File bundlesRoot, String activeBundleId, int maximum) {
        File[] bundles = bundlesRoot.listFiles(new FileFilter() {
            @Override
            public boolean accept(File path) {
                return path.isDirectory();
            }
        });
        if (bundles == null || bundles.length <= maximum) {
            return;
        }
        java.util.Arrays.sort(bundles, new Comparator<File>() {
            @Override
            public int compare(File left, File right) {
                return Long.compare(left.lastModified(), right.lastModified());
            }
        });
        int remove = bundles.length - maximum;
        for (File bundle : bundles) {
            if (remove <= 0) {
                break;
            }
            if (!bundle.getName().equals(activeBundleId)) {
                deleteRecursively(bundle);
                remove -= 1;
            }
        }
    }

    private static void deleteRecursively(File path) {
        if (path == null || !path.exists()) {
            return;
        }
        File[] children = path.listFiles();
        if (children != null) {
            for (File child : children) {
                deleteRecursively(child);
            }
        }
        if (!path.delete()) {
            path.deleteOnExit();
        }
    }
}
