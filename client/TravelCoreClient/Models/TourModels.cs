using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    public sealed class TourDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("description")] public string? Description { get; set; }
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("duration_days")] public int DurationDays { get; set; }
        [JsonPropertyName("base_price")] public decimal BasePrice { get; set; }
        [JsonPropertyName("is_active")] public bool IsActive { get; set; }
        [JsonPropertyName("type")] public string Type { get; set; } = "";
        [JsonPropertyName("client_id")] public int? ClientId { get; set; }
        [JsonPropertyName("seats_total")] public int? SeatsTotal { get; set; }
        [JsonPropertyName("hot_until")] public DateOnly? HotUntil { get; set; }
        [JsonPropertyName("start_date")] public DateOnly StartDate { get; set; }
        [JsonPropertyName("end_date")] public DateOnly EndDate { get; set; }
        [JsonPropertyName("seats_available")] public int? SeatsAvailable { get; set; }
        [JsonPropertyName("legs")] public List<TourLegDto> Legs { get; set; } = new();

        [JsonIgnore] public string CountryName { get; set; } = "";
        [JsonIgnore] public string StartDateDisplay => StartDate.ToString("dd.MM.yyyy");
        [JsonIgnore] public string EndDateDisplay => EndDate.ToString("dd.MM.yyyy");
        [JsonIgnore] public string TypeDisplay => Type == "hot" ? "Готовый" : "Индивидуальный";
        [JsonIgnore] public string ActiveDisplay => IsActive ? "Активен" : "Неактивен";
    }

    public sealed class TourLegDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("tour_id")] public int TourId { get; set; }
        [JsonPropertyName("position")] public int Position { get; set; }
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("city")] public string City { get; set; } = "";
        [JsonPropertyName("arrive_date")] public DateOnly ArriveDate { get; set; }
        [JsonPropertyName("depart_date")] public DateOnly DepartDate { get; set; }
    }

    public sealed class TourCreateRequest
    {
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("description")] public string? Description { get; set; }
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("duration_days")] public int DurationDays { get; set; }
        [JsonPropertyName("base_price")] public decimal BasePrice { get; set; }
        [JsonPropertyName("is_active")] public bool IsActive { get; set; } = true;
        [JsonPropertyName("type")] public string Type { get; set; } = "";
        [JsonPropertyName("client_id")] public int? ClientId { get; set; }
        [JsonPropertyName("seats_total")] public int? SeatsTotal { get; set; }
        [JsonPropertyName("hot_until")] public DateOnly? HotUntil { get; set; }
        [JsonPropertyName("start_date")] public DateOnly StartDate { get; set; }
        [JsonPropertyName("end_date")] public DateOnly EndDate { get; set; }
    }
}
