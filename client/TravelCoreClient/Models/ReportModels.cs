using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    public sealed class BookingMonthReportDto
    {
        [JsonPropertyName("month")] public string Month { get; set; } = "";
        [JsonPropertyName("total_bookings")] public int TotalBookings { get; set; }
        [JsonPropertyName("total_price")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal TotalPrice { get; set; }
        [JsonPropertyName("in_progress_count")] public int InProgressCount { get; set; }
        [JsonPropertyName("in_progress_total")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal InProgressTotal { get; set; }
        [JsonPropertyName("in_progress_percent")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal InProgressPercent { get; set; }
        [JsonPropertyName("completed_count")] public int CompletedCount { get; set; }
        [JsonPropertyName("completed_total")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal CompletedTotal { get; set; }
        [JsonPropertyName("completed_percent")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal CompletedPercent { get; set; }
        [JsonPropertyName("cancelled_count")] public int CancelledCount { get; set; }
        [JsonPropertyName("cancelled_total")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal CancelledTotal { get; set; }
        [JsonPropertyName("cancelled_percent")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal CancelledPercent { get; set; }
        [JsonPropertyName("expired_count")] public int ExpiredCount { get; set; }
        [JsonPropertyName("expired_total")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal ExpiredTotal { get; set; }
        [JsonPropertyName("expired_percent")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal ExpiredPercent { get; set; }
    }

    public sealed class CountryRevenueItemDto
    {
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("country_name")] public string CountryName { get; set; } = "";
        [JsonPropertyName("bookings_count")] public int BookingsCount { get; set; }
        [JsonPropertyName("revenue")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal Revenue { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "RUB";
        [JsonPropertyName("revenue_percent")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal RevenuePercent { get; set; }
    }

    public sealed class CountryRevenueReportDto
    {
        [JsonPropertyName("items")] public List<CountryRevenueItemDto> Items { get; set; } = new();
        [JsonPropertyName("total_revenue")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal TotalRevenue { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "RUB";
    }

    public sealed class BookingStatusShareDto
    {
        [JsonPropertyName("status")] public string Status { get; set; } = "";
        [JsonPropertyName("label")] public string Label { get; set; } = "";
        [JsonPropertyName("category")] public string Category { get; set; } = "";
        [JsonPropertyName("booking_count")] public int BookingCount { get; set; }
        [JsonPropertyName("total_price")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal TotalPrice { get; set; }
        [JsonPropertyName("percentage")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal Percentage { get; set; }
    }

    public sealed class BookingStatusReportDto
    {
        [JsonPropertyName("statuses")] public List<BookingStatusShareDto> Statuses { get; set; } = new();
        [JsonPropertyName("total_bookings")] public int TotalBookings { get; set; }
        [JsonPropertyName("total_price")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal TotalPrice { get; set; }
        [JsonPropertyName("average_check")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal AverageCheck { get; set; }
        [JsonPropertyName("cancelled_count")] public int CancelledCount { get; set; }
        [JsonPropertyName("net_revenue")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal NetRevenue { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "RUB";
    }
}
