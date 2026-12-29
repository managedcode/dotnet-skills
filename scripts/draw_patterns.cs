#:package ManagedCode.Vizerunok
#:property PublishAot=false

// Draws the patterns of the site with the Vizerunok library.
// Reads a JSON array of requests from stdin and writes the pictures with their stories to stdout in the same order.

using System.Buffers.Binary;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Serialization;
using ManagedCode.Vizerunok;

var json = new JsonSerializerOptions
{
    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
    Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    Converters = { new JsonStringEnumConverter(JsonNamingPolicy.KebabCaseLower) },
};

using var input = Console.OpenStandardInput();
using var output = Console.OpenStandardOutput();
var requests = JsonSerializer.Deserialize<Request[]>(input, json) ?? [];
var patterns = new Pattern[requests.Length];

// Counted stitches look like pixels at card and tile sizes. Choose continuous
// linework from the historical atlas and let the library draw every shape.
var schools = Schools.All.Where(school => school.Group == PatternGroup.Historical
    && school.Pen is not ("stitch" or "weave" or "bead")
    && school.Motifs.Any(motif => motif.Subject == PatternSubject.Geometric)).ToArray();
if (schools.Length == 0)
{
    throw new InvalidOperationException("The atlas has no continuous geometric patterns.");
}

// Match the library's spacing for long groups, leaving at least one choice.
var neighbourCount = Math.Min(12, schools.Length - 1);
foreach (var group in requests.Index().GroupBy(request => request.Item.Group ?? $"#{request.Index}"))
{
    var recent = new Queue<string>();
    foreach (var entry in group.GroupBy(member => member.Item.Name))
    {
        // Keep a stable first choice per name, moving only when a neighbour uses it.
        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(entry.Key));
        var choice = BinaryPrimitives.ReadUInt16BigEndian(hash) % schools.Length;
        while (recent.Contains(schools[choice].Key))
        {
            choice = (choice + 1) % schools.Length;
        }

        var school = schools[choice].Key;
        recent.Enqueue(school);
        if (recent.Count > neighbourCount)
        {
            recent.Dequeue();
        }

        foreach (var (index, request) in entry)
        {
            patterns[index] = PatternGenerator.Generate(entry.Key, request.Options with { School = school });
        }
    }
}

JsonSerializer.Serialize(output, requests.Zip(patterns, (request, pattern) =>
    new Picture(request.Id, pattern.Svg, pattern.Explain(PatternLanguage.English))), json);

internal sealed record Request(string Id, string Name, string? Group, PatternShape Shape, PatternTheme Theme,
    PatternMix Mix, PatternScheme? Scheme, int? Grid, int? Variety,
    PatternFigure Figure, double Roundness, double Calm)
{
    [JsonIgnore]
    public PatternOptions Options => new()
    {
        Shape = Shape,
        Theme = Theme,
        Mix = Mix,
        Scheme = Scheme,
        Grid = Grid,
        Variety = Variety,
        Subject = PatternSubject.Geometric,
        Figure = Figure,
        Roundness = Roundness,
        Calm = Calm,
    };
}

internal sealed record Picture(string Id, string Svg, string Story);
