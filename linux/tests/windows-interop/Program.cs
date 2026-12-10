using System.Security.Cryptography;
using System.Text.Json;
using MouseWithoutBorders.Core;

Encryption.InitEncryption();
var plaintext = Enumerable.Range(0, 64).Select(value => (byte)value).ToArray();
var vectors = new List<object>();
foreach (string secret in new[] { "abcd", "abcdefgh2345", "0123456789abcdef" })
{
    Encryption.MyKey = secret;
    var output = new MemoryStream();
    using (var cipher = (CryptoStream)Encryption.GetEncryptedStream(output))
    {
        // MWB discards one encrypted block before reading its first packet.
        cipher.Write(new byte[16]);
        cipher.Write(plaintext);
        cipher.FlushFinalBlock();
    }
    vectors.Add(new
    {
        secret,
        magic = Encryption.Get24BitHash(secret),
        plaintext = Convert.ToBase64String(plaintext),
        encrypted = Convert.ToBase64String(output.ToArray()),
    });
}
File.WriteAllText(args[0], JsonSerializer.Serialize(vectors, new JsonSerializerOptions { WriteIndented = true }));

namespace MouseWithoutBorders.Core
{
    internal static class Package
    {
        internal const int PACKAGE_SIZE = 32;
    }

    internal static class Logger
    {
        internal static void Log(object value) { }
        internal static void LogDebug(string value) { }
    }
}
