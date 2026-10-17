using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class ToursService
    {
        private const int PageSize = 100;

        public static async Task<List<TourDto>> GetAllAsync()
        {
            var tours = new List<TourDto>();
            var offset = 0;

            while (true)
            {
                var url = $"tours?offset={offset}&limit={PageSize}";
                using var response = await ApiClient.Http.GetAsync(url);
                await ApiErrors.ThrowIfErrorAsync(response);
                var page = await ReadResponseAsync<List<TourDto>>(response);
                tours.AddRange(page);

                if (page.Count < PageSize)
                    return tours;

                offset += page.Count;
            }
        }

        public static async Task<TourDto> CreateAsync(TourCreateRequest request)
        {
            using var response = await ApiClient.Http.PostAsJsonAsync("tours", request);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await ReadResponseAsync<TourDto>(response);
        }

        private static async Task<T> ReadResponseAsync<T>(HttpResponseMessage response)
        {
            return await response.Content.ReadFromJsonAsync<T>()
                ?? throw new JsonException("The server returned an empty response.");
        }
    }
}
