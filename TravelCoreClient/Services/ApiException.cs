using System;
using System.Collections.Generic;
using System.Net;
using System.Text;

namespace TravelCoreClient.Services
{
    public class ApiException : Exception
    {
        public HttpStatusCode StatusCode { get; }

        public ApiException(HttpStatusCode statusCode, string message) : base(message)
        {
            StatusCode = statusCode;
        }
    }
}
