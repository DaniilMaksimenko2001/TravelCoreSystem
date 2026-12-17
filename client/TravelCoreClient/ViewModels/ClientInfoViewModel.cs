using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Data;
using System.Windows.Input;
using TravelCoreClient.Commands;
using TravelCoreClient.Models;
using TravelCoreClient.Services;
using TravelCoreClient;

namespace TravelCoreClient.ViewModels
{
    public sealed class ClientInfoViewModel : ViewModelBase
    {
        private const int BookingPageSize = 100;
        private readonly int _clientId;
        private readonly Action _navigateBack;
        private readonly Action<BookingDto> _editBooking;
        private readonly Action<BookingDto> _viewBooking;
        private readonly Func<int, bool> _confirmCancellation;
        private readonly Dictionary<int, TourDto> _toursById = new();
        private string _clientTitle = "Информация о клиенте";
        private string _clientIdText = "";
        private string _surname = "";
        private string _name = "";
        private string _email = "";
        private string _phone = "";
        private string _passport = "";
        private string _createdAt = "";
        private string _totalBookings = "—";
        private string _inProgressBookingsCount = "—";
        private string _completedBookingsCount = "—";
        private string _cancelledBookingsCount = "—";
        private string? _errorMessage;
        private string _statusMessage = "";
        private bool _isLoading = true;
        private bool _hasInProgressBookings;
        private bool _hasCompletedBookings;
        private bool _showInProgressEmptyState;
        private bool _showCompletedEmptyState;
        private bool _hasNoBookings;
        private BookingRow? _selectedInProgressBooking;
        private BookingRow? _selectedCompletedBooking;

        public ClientInfoViewModel(
            int clientId,
            Action navigateBack,
            Action<BookingDto> editBooking,
            Action<BookingDto> viewBooking,
            Func<int, bool> confirmCancellation)
        {
            _clientId = clientId;
            _navigateBack = navigateBack;
            _editBooking = editBooking;
            _viewBooking = viewBooking;
            _confirmCancellation = confirmCancellation;

            var inProgressView = new ListCollectionView(Bookings);
            inProgressView.Filter = item =>
                item is BookingRow row && !row.IsCompleted;
            InProgressBookings = inProgressView;

            var completedView = new ListCollectionView(Bookings);
            completedView.Filter = item =>
                item is BookingRow row && row.IsCompleted;
            CompletedBookings = completedView;

            LoadCommand = new AsyncRelayCommand(LoadAsync);
            BackCommand = new RelayCommand(_navigateBack);
            EditCommand = new AsyncRelayCommand(
                EditBookingAsync,
                parameter => !IsLoading &&
                    parameter is BookingRow row &&
                    BookingWorkflowNavigation.CanOpen(row.Booking));
            RefreshCommand = new AsyncRelayCommand(
                _ => LoadAsync(null),
                parameter => !IsLoading && parameter is BookingRow);
            ViewResultCommand = new AsyncRelayCommand(
                ViewBookingAsync,
                parameter => !IsLoading && parameter is BookingRow { CanViewResult: true });
            CancelCommand = new AsyncRelayCommand(
                CancelBookingAsync,
                parameter => !IsLoading && parameter is BookingRow { CanCancel: true });
        }

        public ObservableCollection<BookingRow> Bookings { get; } = new();
        public ICollectionView InProgressBookings { get; }
        public ICollectionView CompletedBookings { get; }
        public AsyncRelayCommand LoadCommand { get; }
        public ICommand BackCommand { get; }
        public ICommand EditCommand { get; }
        public ICommand RefreshCommand { get; }
        public ICommand ViewResultCommand { get; }
        public ICommand CancelCommand { get; }

        public string ClientTitle { get => _clientTitle; private set => Set(ref _clientTitle, value); }
        public string ClientIdText { get => _clientIdText; private set => Set(ref _clientIdText, value); }
        public string Surname { get => _surname; private set => Set(ref _surname, value); }
        public string Name { get => _name; private set => Set(ref _name, value); }
        public string Email { get => _email; private set => Set(ref _email, value); }
        public string Phone { get => _phone; private set => Set(ref _phone, value); }
        public string Passport { get => _passport; private set => Set(ref _passport, value); }
        public string CreatedAt { get => _createdAt; private set => Set(ref _createdAt, value); }
        public string TotalBookings { get => _totalBookings; private set => Set(ref _totalBookings, value); }
        public string InProgressBookingsCount
        {
            get => _inProgressBookingsCount;
            private set => Set(ref _inProgressBookingsCount, value);
        }
        public string CompletedBookingsCount
        {
            get => _completedBookingsCount;
            private set => Set(ref _completedBookingsCount, value);
        }
        public string CancelledBookingsCount
        {
            get => _cancelledBookingsCount;
            private set => Set(ref _cancelledBookingsCount, value);
        }
        public string? ErrorMessage
        {
            get => _errorMessage;
            private set
            {
                if (Set(ref _errorMessage, value))
                    OnPropertyChanged(nameof(HasError));
            }
        }
        public bool HasError => !string.IsNullOrWhiteSpace(ErrorMessage);
        public string StatusMessage { get => _statusMessage; private set => Set(ref _statusMessage, value); }
        public bool IsLoading
        {
            get => _isLoading;
            private set
            {
                if (Set(ref _isLoading, value))
                    CommandManager.InvalidateRequerySuggested();
            }
        }
        public bool HasInProgressBookings
        {
            get => _hasInProgressBookings;
            private set => Set(ref _hasInProgressBookings, value);
        }
        public bool HasCompletedBookings
        {
            get => _hasCompletedBookings;
            private set => Set(ref _hasCompletedBookings, value);
        }
        public bool ShowInProgressEmptyState
        {
            get => _showInProgressEmptyState;
            private set => Set(ref _showInProgressEmptyState, value);
        }
        public bool ShowCompletedEmptyState
        {
            get => _showCompletedEmptyState;
            private set => Set(ref _showCompletedEmptyState, value);
        }
        public bool HasNoBookings
        {
            get => _hasNoBookings;
            private set => Set(ref _hasNoBookings, value);
        }
        public BookingRow? SelectedInProgressBooking
        {
            get => _selectedInProgressBooking;
            set
            {
                if (Set(ref _selectedInProgressBooking, value))
                {
                    OnPropertyChanged(nameof(EditBookingToolTip));
                    if (value is not null)
                        SelectedCompletedBooking = null;
                    CommandManager.InvalidateRequerySuggested();
                }
            }
        }
        public BookingRow? SelectedCompletedBooking
        {
            get => _selectedCompletedBooking;
            set
            {
                if (Set(ref _selectedCompletedBooking, value))
                {
                    OnPropertyChanged(nameof(ViewResultToolTip));
                    OnPropertyChanged(nameof(CancelBookingToolTip));
                    if (value is not null)
                        SelectedInProgressBooking = null;
                    CommandManager.InvalidateRequerySuggested();
                }
            }
        }
        public string EditBookingToolTip =>
            BookingWorkflowNavigation.GetOpenTooltip(SelectedInProgressBooking?.Booking);
        public string ViewResultToolTip => SelectedCompletedBooking is null
            ? "Выберите бронирование в списке."
            : "Просмотреть результат бронирования.";
        public string CancelBookingToolTip => SelectedCompletedBooking is null
            ? "Выберите бронирование в списке."
            : SelectedCompletedBooking.CanCancel
                ? "Отменить выбранное бронирование."
                : "Отменить бронь в текущем статусе нельзя.";

        private async Task LoadAsync(object? _)
        {
            IsLoading = true;
            ErrorMessage = null;

            try
            {
                if (_clientId <= 0)
                    throw new InvalidOperationException("Не удалось определить ID клиента.");

                var clientTask = ClientsService.GetByIdAsync(_clientId);
                var bookingsTask = GetAllBookingsAsync();
                var toursTask = ToursService.GetAllAsync();
                await Task.WhenAll(clientTask, bookingsTask, toursTask);

                var client = await clientTask;
                var bookings = await bookingsTask;
                _toursById.Clear();
                foreach (var tour in await toursTask)
                    _toursById.Add(tour.Id, tour);

                ClientTitle = $"{client.Surname} {client.Name}".Trim();
                ClientIdText = client.Id.ToString();
                Surname = client.Surname;
                Name = client.Name;
                Email = DisplayValue(client.Email);
                Phone = DisplayValue(client.Phone);
                Passport = DisplayValue(client.Passport);
                CreatedAt = client.CreatedAt?.ToString("dd.MM.yyyy") ?? "—";

                var rows = bookings
                    .Where(booking =>
                        booking.OrganizerClientId == _clientId ||
                        booking.Travelers.Any(traveler => traveler.ClientId == _clientId))
                    .OrderByDescending(booking => booking.CreatedAt)
                    .ThenByDescending(booking => booking.Id)
                    .Select(CreateRow)
                    .ToList();

                Bookings.Clear();
                foreach (var row in rows)
                    Bookings.Add(row);
                ((ListCollectionView)InProgressBookings).Refresh();
                ((ListCollectionView)CompletedBookings).Refresh();

                var cancelledCount = rows.Count(row => row.Status == "cancelled");
                var completedCount = rows.Count(
                    row => row.IsCompleted && row.Status != "cancelled");
                var inProgressCount = rows.Count - completedCount - cancelledCount;
                TotalBookings = rows.Count.ToString();
                InProgressBookingsCount = inProgressCount.ToString();
                CompletedBookingsCount = completedCount.ToString();
                CancelledBookingsCount = cancelledCount.ToString();
                HasInProgressBookings = inProgressCount > 0;
                HasCompletedBookings = rows.Count - inProgressCount > 0;
                ShowInProgressEmptyState = rows.Count > 0 && inProgressCount == 0;
                ShowCompletedEmptyState = rows.Count > 0 && rows.Count - inProgressCount == 0;
                HasNoBookings = rows.Count == 0;
                StatusMessage = $"Загружено бронирований: {rows.Count}";
                ClearSelections();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ErrorMessage = ApiErrors.Describe(ex);
                    StatusMessage = $"Не удалось загрузить информацию о клиенте: {ErrorMessage}";
                }
            }
            finally
            {
                IsLoading = false;
            }
        }

        private async Task EditBookingAsync(object? parameter)
        {
            if (parameter is not BookingRow row ||
                !BookingWorkflowNavigation.CanOpen(row.Booking))
                return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                if (!BookingWorkflowNavigation.CanOpen(booking))
                {
                    await LoadAsync(null);
                    ShowError(BookingWorkflowNavigation.GetUnavailableReason(booking));
                    return;
                }

                _editBooking(booking);
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private async Task ViewBookingAsync(object? parameter)
        {
            if (parameter is not BookingRow row || !row.CanViewResult)
                return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                if (booking.Status is not ("cancelled" or "completed" or "expired"))
                {
                    await LoadAsync(null);
                    ShowError("Просмотр доступен только для завершённой, отменённой или истёкшей брони.");
                    return;
                }

                _viewBooking(booking);
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private async Task CancelBookingAsync(object? parameter)
        {
            if (parameter is not BookingRow row || !row.CanCancel ||
                !_confirmCancellation(row.Id))
                return;

            try
            {
                await BookingWizardService.CancelBookingAsync(row.Id);
                await LoadAsync(null);
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private BookingRow CreateRow(BookingDto booking)
        {
            _toursById.TryGetValue(booking.TourId, out var tour);
            return new BookingRow
            {
                Booking = booking,
                Destination = tour?.Name ?? "—",
                StartDate = booking.DepartureDate?.ToDateTime(TimeOnly.MinValue)
                    ?? (tour == null
                        ? null
                        : tour.StartDate.ToDateTime(TimeOnly.MinValue))
            };
        }

        private static async Task<List<BookingDto>> GetAllBookingsAsync()
        {
            var bookings = new List<BookingDto>();
            var offset = 0;
            List<BookingDto> page;
            do
            {
                page = await BookingWizardService.GetBookingsPageAsync(
                    offset, BookingPageSize);
                bookings.AddRange(page);
                offset += page.Count;
            }
            while (page.Count == BookingPageSize);

            return bookings;
        }

        private void ClearSelections()
        {
            SelectedInProgressBooking = null;
            SelectedCompletedBooking = null;
        }

        private void ShowError(Exception ex)
        {
            if (!ApiErrors.IsUnauthorized(ex))
                ShowError(ApiErrors.Describe(ex));
        }

        private void ShowError(string message)
        {
            ErrorMessage = message;
            StatusMessage = message;
        }

        private static string DisplayValue(string? value) =>
            string.IsNullOrWhiteSpace(value) ? "—" : value;
    }
}
