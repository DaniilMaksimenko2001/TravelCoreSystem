using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Text;

namespace TravelCoreClient.Services
{
    public static class ApiClient
    {
        public static HttpClient Http { get; } = new(
            new AuthHeaderHandler { InnerHandler = new HttpClientHandler() })
        {
            BaseAddress = new Uri("http://127.0.0.1:8000/"),
            Timeout = TimeSpan.FromSeconds(30)
        };
    }
}
