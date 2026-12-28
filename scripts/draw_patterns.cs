#:package ManagedCode.Vizerunok
#:property PublishAot=false

// Draws the patterns of the site with the Vizerunok library.
// Reads a JSON array of requests from stdin and writes the pictures with their stories to stdout in the same order.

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

// Neighbours of one group never get the same kind of pattern, so a group is drawn as a whole.
foreach (var group in requests.Index().GroupBy(request => request.Item.Group ?? $"#{request.Index}"))
{
    var members = group.ToArray();
    var drawn = members[0].Item.Group is null
        ? [PatternGenerator.Generate(members[0].Item.Name, members[0].Item.Options)]
        : PatternGenerator.GenerateGroup(members.Select(member => (member.Item.Name, (PatternOptions?)member.Item.Options)));
    foreach (var (member, pattern) in members.Zip(drawn))
    {
        patterns[member.Index] = pattern;
    }
}

JsonSerializer.Serialize(output, requests.Zip(patterns, (request, pattern) =>
    new Picture(request.Id, pattern.Svg, pattern.Explain(PatternLanguage.English))), json);

internal sealed record Request(string Id, string Name, string? Group, PatternShape Shape, PatternTheme Theme,
    PatternMix Mix, PatternScheme? Scheme, int? Grid, int? Variety, PatternSubject Subject)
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
        Subject = Subject,
    };
}

internal sealed record Picture(string Id, string Svg, string Story);
