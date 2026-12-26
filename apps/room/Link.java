package it.marklviii.stanza;

import android.content.Context;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.nio.file.Files;
import java.security.*;
import java.security.cert.*;
import javax.net.ssl.*;
import org.json.JSONObject;

final class Link {
    static File external(Context c, String name) throws IOException {
        File dir = c.getExternalFilesDir(null);
        if (dir == null) throw new IOException();
        return new File(dir, name);
    }

    // Only the digest leaves the app during USB pairing.
    static synchronized byte[] identity(Context c) throws Exception {
        File local = new File(c.getFilesDir(), "identity");
        if (!local.exists()) {
            byte[] key = new byte[32];
            new SecureRandom().nextBytes(key);
            Files.write(local.toPath(), key);
        }
        byte[] key = Files.readAllBytes(local.toPath());
        if (key.length != 32) throw new IOException();
        Files.write(external(c,"fingerprint").toPath(), MessageDigest.getInstance("SHA-256").digest(key));
        return key;
    }

    static SSLSocket connect(Context c, boolean voice) throws Exception {
        return connect(c,voice?1:0);
    }

    static SSLSocket connect(Context c, int mode) throws Exception {
        JSONObject pc = new JSONObject(new String(Files.readAllBytes(external(c,"pc.json").toPath()), "UTF-8"));
        return connect(c, mode, pc.getInt("port"));
    }

    static SSLSocket connect(Context c, int mode, int port) throws Exception {
        JSONObject pc = new JSONObject(new String(Files.readAllBytes(external(c,"pc.json").toPath()), "UTF-8"));
        byte[] pinned = Base64.decode(pc.getString("key"), Base64.DEFAULT);
        X509TrustManager trust = new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException {
                throw new CertificateException();
            }
            public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
                if (chain == null || chain.length == 0 ||
                    !MessageDigest.isEqual(pinned, chain[0].getPublicKey().getEncoded()))
                    throw new CertificateException("Chiave PC diversa");
                chain[0].checkValidity();
            }
        };
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(null, new TrustManager[]{trust}, null);
        SSLSocket socket = (SSLSocket)tls.getSocketFactory().createSocket();
        try {
            socket.setTcpNoDelay(true);
            socket.setSoTimeout(4500);
            socket.connect(new InetSocketAddress(pc.getString("ip"),port),3000);
            socket.startHandshake();
            OutputStream out = socket.getOutputStream();
            out.write(identity(c));
            out.write(mode);
            out.flush();
            int reply = socket.getInputStream().read();
            if (reply == 'L') throw new IOException("Sblocca JARVIS sul PC");
            if (reply == 'N') throw new IOException("Riavvia JARVIS sul computer");
            if (reply == 'B') throw new IOException("Microfono remoto occupato");
            if (reply != 'K') throw new IOException("Ripeti l’abbinamento USB");
            socket.setSoTimeout(35000);
            return socket;
        } catch (Exception e) {
            socket.close();
            throw e;
        }
    }

    static String error(Exception e) {
        if (e instanceof FileNotFoundException || e instanceof java.nio.file.NoSuchFileException)
            return "Completa l’abbinamento USB";
        if (e instanceof SSLException) return "Verifica il certificato e ripeti l’abbinamento USB";
        if (e.getClass() == IOException.class && e.getMessage()!=null) return e.getMessage();
        return "Controlla Wi-Fi e JARVIS sul PC";
    }
}
